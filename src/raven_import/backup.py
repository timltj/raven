"""One encrypted file with everything that a host has of Raven: the data of the bot and of the agent, `.env` and `me/`.
`./raven` runs it in a container, for `./raven backup` and `./raven restore`.

    python -m raven_import.backup save    `.env` and `me/` go in as a tar, and the backup comes out
    python -m raven_import.backup open    a backup goes in, and `.env` and `me/` come out as a tar
    python -m raven_import.backup fill    a backup goes in, and its data takes the place of what is in the two volumes

The password is always the first line of the input, because every list of programs shows arguments.

The file is a line with the salt, and then the bytes of a Fernet token with a tar.gz in it. The key comes from the
password with scrypt. Fernet gives nothing back unless every byte is right. For that it needs the whole file in the
memory, and a few hundred chats with 200 messages each are small.
"""

import base64
import io
import os
import re
import shutil
import sys
import tarfile
import traceback
from pathlib import Path

from cryptography.fernet import Fernet, InvalidToken
from cryptography.hazmat.primitives.kdf.scrypt import Scrypt

from raven.agent.attachments import FilesState
from raven.cli import ROOT, CommandError, only_one_run
from raven.core.schema_version import FILE, NOT_WHOLE, VERSION, WrongVersionError, check_data, check_version
from raven.core.storage import StateFile, write_whole
from raven_import.errors import RefusedError

START = b"raven-backup 1 "
SALT = re.compile(rb"[A-Za-z0-9_-]{22}==")
SHORTEST = 12  # The file can end up anywhere, and there someone can try passwords as fast as their computer allows.
NEW = ".restored"  # In the volume: what a restore has unpacked, before it takes the place of the data.
NOT_DATA = {"run.lock", NEW}
# Where the files of the bot, of the agent and of the host are in the tar. A backup from before the agent, or without it, has
# none of the second kind. Then the agent begins with what the bot knows.
DATA, AGENT, HOST = "data/", "agent/", "host/"
# Of the agent, these come again by themselves: the opened attachments, and what the engine and Claude's programs keep to be
# faster. The first one can be large.
NOT_KEPT = ("files", "home/.cache", NEW)
OF_HOST = re.compile(r"\.env|me/.+")

NO_BACKUP = "That file is no backup of Raven."
NOT_OPEN = "The password is wrong, or the file is cut off or changed."
TOO_SHORT = f"The password needs at least {SHORTEST} signs."
NO_DATA = "There is no data yet, so there is nothing to back up."
NO_HOST = "I can't read .env and me/, so there is no backup."


def work(step: str, typed: bytes, data: Path, agent: Path) -> bytes:
    """Do one step. `typed` is the whole input, and what comes back is the whole output. `data` and `agent` are the folders of
    the two volumes. The second one is empty if there is no agent."""
    password, _, rest = typed.partition(b"\n")
    if step == "save":
        return _save(password, rest, data, agent)
    pack = _open(password, rest)
    if step == "open":
        return _host_files(pack)
    _fill(pack, data, agent)
    return b""


def _save(password: bytes, host: bytes, data: Path, agent: Path) -> bytes:
    if len(password.decode(errors="replace")) < SHORTEST:
        raise RefusedError(TOO_SHORT)
    if not (data / "app.json").exists():
        raise RefusedError(NO_DATA)
    check_data(data)
    packed = io.BytesIO()
    with tarfile.open(fileobj=packed, mode="w:gz") as pack:
        for path in sorted(data.rglob("*")):
            name = path.relative_to(data)
            if name.parts[0] not in NOT_DATA:
                pack.add(path, f"{DATA}{name}", recursive=False)
        _add_agent_files(pack, agent)
        _add_host_files(pack, host)
    salt = base64.urlsafe_b64encode(os.urandom(16))
    sealed = Fernet(_key(password, salt)).encrypt(packed.getvalue())
    # Not as base64: Python reads that also with a sign too few or too many, and here each byte counts.
    return START + salt + b"\n" + base64.urlsafe_b64decode(sealed)


def _add_agent_files(pack: tarfile.TarFile, agent: Path) -> None:
    """Only files and folders. A link is one of ours to a skill in the image, which the agent makes again at its start, or
    Claude made it, and then nobody knows where it leads on another host."""
    for path in sorted(agent.rglob("*")):
        name = path.relative_to(agent)
        if path.is_symlink() or not (path.is_file() or path.is_dir()):
            continue
        if not any(name.is_relative_to(each) for each in NOT_KEPT):
            pack.inodes = {}  # Else a second name of the same file becomes a link in the tar.  # type: ignore[attr-defined]
            pack.add(path, f"{AGENT}{name}", recursive=False)


def _add_host_files(pack: tarfile.TarFile, host: bytes) -> None:
    names = set()
    try:
        with tarfile.open(fileobj=io.BytesIO(host), mode="r:") as given:
            for member in given:
                if member.isfile() and OF_HOST.fullmatch(member.name):
                    names.add(member.name)
                    pack.addfile(member.replace(name=f"{HOST}{member.name}"), given.extractfile(member))
    except tarfile.TarError, OSError:
        raise RefusedError(NO_HOST) from None
    if ".env" not in names:
        raise RefusedError(NO_HOST)


def _key(password: bytes, salt: bytes) -> bytes:
    return base64.urlsafe_b64encode(Scrypt(salt=salt, length=32, n=2**17, r=8, p=1).derive(password))


def _open(password: bytes, file: bytes) -> tarfile.TarFile:
    """The whole file is checked here, before anything of it is used."""
    head, _, sealed = file.partition(b"\n")
    if not head.startswith(START):
        raise RefusedError(NO_BACKUP)
    salt = head.removeprefix(START)
    try:
        if not SALT.fullmatch(salt):
            raise InvalidToken
        packed = Fernet(_key(password, salt)).decrypt(base64.urlsafe_b64encode(sealed))
    except InvalidToken:
        raise RefusedError(NOT_OPEN) from None
    pack = tarfile.open(fileobj=io.BytesIO(packed), mode="r:gz")  # noqa: SIM115 (it is only in the memory)
    check_version(_version(pack))
    return pack


def _version(pack: tarfile.TarFile) -> str | None:
    name = f"{DATA}{FILE}"
    file = pack.extractfile(name) if name in pack.getnames() else None
    return file.read().decode() if file else None


def _host_files(pack: tarfile.TarFile) -> bytes:
    packed = io.BytesIO()
    with tarfile.open(fileobj=packed, mode="w") as host:
        for member in pack:
            if member.name.startswith(HOST):
                new = tarfile.TarInfo(member.name.removeprefix(HOST))
                new.size, new.mtime, new.mode = member.size, member.mtime, 0o600
                host.addfile(new, pack.extractfile(member))
    return packed.getvalue()


def _fill(pack: tarfile.TarFile, data: Path, agent: Path) -> None:
    """After a stop at any place, the old data is still whole, or the app doesn't start until this is done again."""
    places = {data: DATA, agent: AGENT}
    with only_one_run(data):
        try:
            for place, start in places.items():
                _unpack(pack, start, place / NEW)
            files = data / NEW / "agent/files.json"
            if files.exists():  # They aren't in the backup, so the bot has to bring them again.
                StateFile(files, FilesState()).change(given=[])
        except OSError:
            for place in places:
                shutil.rmtree(place / NEW, ignore_errors=True)
            raise
        os.sync()
        write_whole(data / FILE, f"{NOT_WHOLE}\n")
        for place in places:
            for path in place.iterdir():
                if path.name not in {*NOT_DATA, FILE}:
                    shutil.rmtree(path) if path.is_dir() and not path.is_symlink() else path.unlink()
            for path in (place / NEW).iterdir():
                if path.name != FILE:
                    path.replace(place / path.name)
            shutil.rmtree(place / NEW)
        os.sync()
        write_whole(data / FILE, _version(pack) or f"{VERSION}\n")


def _unpack(pack: tarfile.TarFile, start: str, new: Path) -> None:
    shutil.rmtree(new, ignore_errors=True)
    new.mkdir(mode=0o700)
    its = [each.replace(name=each.name.removeprefix(start)) for each in pack if each.name.startswith(start)]
    pack.extractall(new, its, filter="data")


def main() -> None:
    os.umask(0o077)
    try:
        sys.stdout.buffer.write(work(sys.argv[1], sys.stdin.buffer.read(), ROOT / "data", ROOT / "agent"))
        sys.stdout.buffer.flush()
    except (RefusedError, CommandError, WrongVersionError) as why:
        sys.exit(str(why))
    except OSError:
        sys.exit("I can't read or write a file. Is the disk full? Do the same step again.")
    except KeyboardInterrupt:
        sys.exit("Stopped.")
    except Exception as bug:  # Its text and a normal traceback can quote a chat.
        frame = traceback.extract_tb(bug.__traceback__)[-1]
        sys.exit(f"Stopped because of a {type(bug).__name__} at {Path(frame.filename).name}:{frame.lineno}.")


if __name__ == "__main__":
    main()
