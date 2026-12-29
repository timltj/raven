"""The encrypted files of an export from Telegram for Mac. What is decrypted is only in the memory.

The folder has `Telegram Export.html` with the data for the key, and `data/<xx>/<file id>.<part>.js` with the parts of
all files. PBKDF2 makes the key, HMAC-SHA256 checks each part, and AES-256-CTR has the text.
"""

import base64
import hashlib
import hmac
import json
import re
from collections.abc import Iterator, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes

from raven_import.errors import RefusedError

START = "Telegram Export.html"
DATA = "data"
CONFIG = re.compile(r'id="tgx-config">(.*?)</script>', re.DOTALL)
PART = re.compile(r'tgx\("([0-9a-f]{16})",(\d+),"([A-Za-z0-9+/=]*)"\);\s*')
FILE_ID = re.compile(r"[0-9a-f]{16}")
MOST_PART = 64 << 20  # Bytes. Telegram makes parts of about 1.4 MB.
INSIDE = re.compile(r"data(/[0-9a-f]{2}(/[0-9a-f]{16}\.\d+\.js)?)?")  # Every path beside the first file.
FINDER = ".DS_Store"  # The Mac puts it in any folder that someone opens.
IN_CHAT = re.compile(r"chats/([^/]+)/(.+)", re.DOTALL)
PAGE = re.compile(r"messages(\d*)\.html")

NOT_ONLY = "In that folder is something that an export doesn't have. Nothing was deleted."
NO_EXPORT = "That folder is no export from Telegram for Mac, or its first file is damaged."
WRONG_PASSWORD = "That password doesn't open the export."
DAMAGED = "The export is cut off or damaged, so nothing comes in. Make a new one."
NOT_FULL = "There are no chats in the export that I can read. Make one of all personal chats, in the format HTML."
WRONG = (OSError, ValueError, LookupError, TypeError, AttributeError)  # What a damaged file can cause.


@dataclass(frozen=True)
class Entry:
    """A file in the list of the export."""

    id: str
    size: int  # In bytes, as the list says.
    parts: int


@dataclass(frozen=True)
class Folder:
    """The one of a chat."""

    pages: Iterator[str]  # In their order.
    files: Mapping[str, Entry]  # By their path in it. A path is only looked up here, and never on the disk.


class EncryptedExport:
    def __init__(self, folder: Path, password: str) -> None:
        self._folder = folder
        config = _config(folder)
        try:
            kdf, self._index, self._export = config["kdf"], config["index"], bytes.fromhex(config["export"])
            master = hashlib.pbkdf2_hmac("sha256", password.encode(), base64.b64decode(kdf["salt"]), kdf["iterations"])
            check = bytes.fromhex(kdf["check"])
        except WRONG:
            raise RefusedError(NO_EXPORT) from None
        self._key = hmac.digest(master, b"TGX1 encryption key\x01", "sha256")
        self._mac = hmac.digest(master, b"TGX1 authentication key\x01", "sha256")
        if not hmac.compare_digest(hmac.digest(self._mac, b"TGX1 password check" + self._export, "sha256"), check):
            raise RefusedError(WRONG_PASSWORD)

    def chats(self) -> Iterator[Folder]:
        """The folder of each chat. Every part of every file in the export must be there."""
        try:
            files = json.loads(self._read(self._index["id"], self._index["chunks"]))["files"]
            there = {path.name for path in (self._folder / DATA).glob("*/*.js")}
            folders: dict[str, dict[str, Entry]] = {}
            for name, file_id, size, parts in files:
                if any(f"{file_id}.{part}.js" not in there for part in range(parts)):
                    raise RefusedError(DAMAGED)
                if found := IN_CHAT.fullmatch(name):
                    folders.setdefault(found[1], {})[found[2]] = Entry(file_id, int(size), parts)
        except WRONG:
            raise RefusedError(DAMAGED) from None
        chats = [Folder(self._pages(files), files) for files in folders.values() if any(map(PAGE.fullmatch, files))]
        if not chats:
            raise RefusedError(NOT_FULL)
        yield from chats

    def _pages(self, files: Mapping[str, Entry]) -> Iterator[str]:
        pages = {int(found[1] or 1): file for name, file in files.items() if (found := PAGE.fullmatch(name))}
        for _, page in sorted(pages.items()):
            try:
                yield self._read(page.id, page.parts).decode("utf-8")
            except WRONG:
                raise RefusedError(DAMAGED) from None

    def content(self, file: Entry, most: int) -> bytes | None:
        """What is in an attachment, in the memory. None if it is damaged, or not as large as the list says, or larger
        than `most` bytes."""
        found = b""
        try:
            for number in range(file.parts):
                found += self._part(file.id, number, number == file.parts - 1)
                if len(found) > min(most, file.size):
                    return None
        except WRONG:
            return None
        return found if len(found) == file.size else None

    def _read(self, file_id: str, parts: int) -> bytes:
        return b"".join(self._part(file_id, number, number == parts - 1) for number in range(parts))

    def _part(self, file_id: str, number: int, is_last: bool) -> bytes:
        if not FILE_ID.fullmatch(file_id):
            raise ValueError("no id of a file")
        path = self._folder / DATA / file_id[:2] / f"{file_id}.{number}.js"
        if path.is_symlink() or path.stat().st_size > MOST_PART:
            raise ValueError("no part of an export")
        found = PART.fullmatch(path.read_text("ascii"))
        if found is None or (found[1], int(found[2])) != (file_id, number):
            raise ValueError("another part")
        data = base64.b64decode(found[3], validate=True)
        sealed, tag = data[:-32], data[-32:]
        header = b"TGX1" + self._export + bytes.fromhex(file_id) + number.to_bytes(4) + bytes([is_last])
        if not hmac.compare_digest(hmac.digest(self._mac, header + sealed, "sha256"), tag):
            raise ValueError("a wrong check sum")
        cipher = Cipher(algorithms.AES(self._key), modes.CTR(sealed[:16])).decryptor()
        return cipher.update(sealed[16:]) + cipher.finalize()


def _config(folder: Path) -> Any:
    try:
        found = CONFIG.search((folder / START).read_text(encoding="utf-8"))
        return json.loads(found[1]) if found else {}
    except WRONG:
        raise RefusedError(NO_EXPORT) from None


def export_id(folder: Path) -> str:
    """The id that Telegram gave this export. It needs no password."""
    try:
        return str(_config(folder)["export"])
    except WRONG:
        raise RefusedError(NO_EXPORT) from None


def empty_export(folder: Path) -> None:
    """Delete all of an export but its first file and its folder, and only if nothing else is in there."""
    inside = [(top / name) for top, folders, files in folder.walk() for name in (*folders, *files)]
    for path in inside:
        name = path.relative_to(folder).as_posix()
        if path.is_symlink() or not (path.name == FINDER or name == START or INSIDE.fullmatch(name)):
            raise RefusedError(NOT_ONLY)
    # The first file says which export it is. As long as it is there, the same step can do the rest after a stop.
    for path in sorted(inside, key=lambda path: -len(path.parts)):
        if path != folder / START:
            path.rmdir() if path.is_dir() else path.unlink()


def delete_rest(folder: Path, export: str) -> bool:
    """Delete what `empty_export` left. False if the folder is still there, such as because it is mounted."""
    try:
        if (folder / START).exists() and export_id(folder) == export:
            (folder / START).unlink()
        folder.rmdir()
    except FileNotFoundError:
        return True
    except OSError:
        return False
    return True
