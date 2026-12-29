"""Attachments that the import brought in. Telegram gives a bot nothing from before it was connected, so they stay on the
disk: in `attachments/` in the folder of their chat, each under the number of its message.

`File.id` says where one is, such as "import:1234/5678". Telegram makes the numbers of all others, and they never have a
colon. `ChatStore` deletes a file in the same step as its message.
"""

import os
import re
import stat
from collections.abc import Callable
from pathlib import Path

from raven.core.storage import write_whole
from raven.telegram.api import TelegramRejectedError

FOLDER = "attachments"  # In the one of the chat.
PREVIEW = "-preview"  # After the number, for the small picture of it.
NUMBER = re.compile(r"import:([0-9]{1,20})/([0-9]{1,20}(?:-preview)?)")

Download = Callable[[str, int, float], bytes]  # `Gateway.download`.


def number_of(chat: int, name: str) -> str:
    return f"import:{chat}/{name}"


def put(folder: Path, message: int, content: bytes, is_preview: bool = False) -> str:
    """Store an attachment in the folder of a chat. Returns what `File` calls it."""
    name = f"{message}{PREVIEW if is_preview else ''}"
    write_whole(folder / FOLDER / name, content)
    return number_of(int(folder.name), name)


def keep_only(folder: Path, numbers: set[str]) -> None:
    """Delete each attachment of a chat that isn't one of these."""
    if (its := folder / FOLDER).is_dir():
        for path in its.iterdir():
            if number_of(int(folder.name), path.name) not in numbers:
                path.unlink()


class WithImported:
    """A `Download` for all attachments: what the import brought in comes from the disk, and the rest from Telegram. Any
    thread may use it."""

    def __init__(self, chats: Path, telegram: Download) -> None:
        self._chats = chats
        self._telegram = telegram

    def __call__(self, number: str, most: int, seconds: float) -> bytes:
        if (found := NUMBER.fullmatch(number)) is None:
            return self._telegram(number, most, seconds)
        content = read_plain(self._chats / found[1] / FOLDER / found[2], most)
        if content is None:  # Its message was deleted in the meantime.
            raise TelegramRejectedError(404)
        return content


def read_plain(path: Path, most: int) -> bytes | None:
    """None if there is none, or if it is something else than a plain file of this size."""
    try:
        # Without O_NONBLOCK, a pipe in its place would hold the bot forever.
        number = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        try:
            about = os.fstat(number)
            if not stat.S_ISREG(about.st_mode) or about.st_size > most:
                return None
            with os.fdopen(number, "rb", closefd=False) as file:
                return file.read()
        finally:
            os.close(number)  # Also of a folder, which `fdopen` refuses and leaves open.
    except OSError:
        return None
