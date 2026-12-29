"""What the bot has of the memory: the files of an older Raven or of the import, until the agent has them.

The agent keeps the memory (`raven_agent/storage/memory.py`), and nobody else does. An older Raven kept it here, with a copy from
before each run that could change it in `versions/`. If the name of one begins with `.open-`, that run never got to its end,
and the copy counts.
"""

import shutil
from pathlib import Path

from raven.chats.owner_profile import OwnerProfile
from raven.chats.store import ChatStore
from raven_interface.work import FACTS, VOICE, Known, Person


def known(chats: ChatStore, shared: OwnerProfile) -> Known:
    """All of it, letter for letter."""
    texts = shared.texts()
    people = [
        Person(chat=chat, name=chats.state(chat).name, files=files)
        for chat in chats.all()
        if (files := _files(chats, chat))
    ]
    return Known(voice=texts[VOICE], facts=texts[FACTS], people=people)


def delete_old(data: Path, chats: ChatStore) -> None:
    """The agent has the memory, so what an older Raven left goes: that, and what its own runs of Claude had. The voice and
    the facts stay as they came from `me/`, because a draft may have the links in them."""
    folders = [chats.folder(chat) / name for chat in chats.all() for name in ("versions", "memory", "sessions")]
    for folder in [*folders, data / "assistant", data / "stickers"]:
        shutil.rmtree(folder, ignore_errors=True)


def _files(chats: ChatStore, chat: int) -> dict[str, str]:
    """The text of each file, by its name."""
    [folder, *_] = [*sorted((chats.folder(chat) / "versions").glob(".open-*")), chats.memory(chat)]
    return {
        str(path.relative_to(folder)): path.read_text(encoding="utf-8", errors="replace")
        for path in sorted(folder.rglob("*"))
        if path.is_file() and not path.is_symlink()
    }
