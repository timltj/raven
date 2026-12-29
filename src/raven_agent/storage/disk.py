"""Files that are written whole, so that a stop leaves the old one or the new one, and those of the chats."""

import json
import os
from pathlib import Path
from typing import Any


def read_chat(chats: Path, chat: int) -> list[dict[str, Any]]:
    """Its messages, and in the last line the version. A `FileNotFoundError` if the chat is gone."""
    return [json.loads(line) for line in (chats / f"{chat}.jsonl").read_text(encoding="utf-8").splitlines()]


def write_whole(path: Path, text: str) -> None:
    """When it returns, the file survives a power cut."""
    new = path.with_name(f".{path.name}.new")
    new.unlink(missing_ok=True)
    with os.fdopen(os.open(new, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w", encoding="utf-8") as file:
        file.write(text)
        file.flush()
        os.fsync(file.fileno())
    new.replace(path)
    folder = os.open(path.parent, os.O_RDONLY)
    try:
        os.fsync(folder)
    finally:
        os.close(folder)
