"""The step `look`: the owner reads what Claude remembers about some people, before the app runs.

It is the only part of the import that shows names and words. So it works only in a Terminal, where neither a log nor
another program reads along. It writes nothing.
"""

import sys
from pathlib import Path

from raven.chats.state import ChatState, Message
from raven.chats.store import names_of
from raven.core.storage import DamagedError, read_lines, read_whole
from raven_import.errors import RefusedError
from raven_import.notes import NOT_FILLED, NotesFile
from raven_import.volume import BROKEN

NO_TERMINAL = "This step shows names and words, so it works only in a Terminal."
WHICH = "The number of a person, or only Enter to end: "
NO_SUCH = "There is no such number."
NOTHING = "Claude remembers nothing about this person."
END = "Is something wrong in several of them? Then nothing is lost: chats can be read again."


class Screen:
    """The Terminal of the owner."""

    def __init__(self) -> None:
        if not (sys.stdin.isatty() and sys.stdout.isatty()):
            raise RefusedError(NO_TERMINAL)

    def ask(self, question: str) -> str:
        print(question, end="", flush=True)
        return sys.stdin.readline().strip()  # Empty at the end of the input too.

    def show(self, text: str) -> None:
        """Without the signs that a Terminal takes as a command. A person can have written one."""
        print("\n".join("".join(sign for sign in line if sign.isprintable()) for line in text.split("\n")), flush=True)


def look(data: Path, screen: Screen) -> str:
    try:
        people = _people(data)
        screen.show("\n".join(f"{number:3}  {name}" for number, (name, _) in enumerate(people, 1)))
        while typed := screen.ask(f"\n{WHICH}"):
            if not typed.isdecimal() or not 1 <= int(typed) <= len(people):
                screen.show(NO_SUCH)
                continue
            name, folder = people[int(typed) - 1]
            files = sorted(path for path in folder.rglob("*") if path.is_file() and not path.is_symlink())
            texts = [path.read_text(encoding="utf-8", errors="replace").strip() for path in files]
            screen.show("\n".join([f"\n--- {name} ---", *(texts or [NOTHING])]))
    except DamagedError:
        raise RefusedError(BROKEN) from None
    return END


def _people(data: Path) -> list[tuple[str, Path]]:
    """The name of each person and the folder of the memory. The one with the most messages comes first."""
    folders = {int(path.parent.name): path.parent for path in (data / "chats").glob("[0-9]*/state.json")}
    states = {chat: state for chat, path in folders.items() if (state := read_whole(path / "state.json", ChatState))}
    if not states:
        raise RefusedError(NOT_FILLED)
    notes = NotesFile(data)
    read = (
        {chat: each.reading.messages for chat, each in notes.now.chats.items() if each.reading} if notes.exists else {}
    )
    names = names_of(states)

    def count(chat: int) -> int:
        """What Claude has read. The app keeps only the latest ones of these."""
        return read.get(chat) or len(read_lines(folders[chat] / "history.jsonl", Message))

    return [(names[chat], folders[chat] / "memory") for chat in sorted(states, key=lambda chat: (-count(chat), chat))]
