"""What Raven knows for longer than a conversation. It is the auto memory of the Agent SDK: a folder in which Claude writes
with its own tools.

    work/CLAUDE.md             ours. It brings the voice and the facts into each conversation. A skill says how to keep the rest
    work/memory/MEMORY.md      the index, which the engine always loads
    work/memory/voice.md       how the owner writes
    work/memory/facts.md       about the owner
    work/memory/mira-2001.md   a person: the first name, and the number of the chat
    memory-taken               stands for what the bot gave at the first start
    deleted.json               the numbers of messages that were deleted
    memory-of-2026-12-28       the copy of the last night, in case something goes wrong

The folder is inside of `work`, because the engine silently leaves out an import from anywhere else.
"""

import json
import os
import re
import shutil
from collections.abc import Collection, Sequence
from datetime import datetime, timedelta
from hashlib import sha256
from pathlib import Path, PurePath

from raven_agent.storage.disk import write_whole
from raven_interface.sources import names, without
from raven_interface.work import FACTS, INDEX, VOICE, Known, Memory, MemoryFile, Person, Took

MEMORY = "memory"  # In the work folder of Claude.
COPY = "memory-of-"
NIGHT_ENDS = timedelta(hours=3)  # After midnight. Then the copy is made.
LONGEST_NAME = 40  # The name of a file has room for 255 bytes.
DELETED = "deleted.json"  # Numbers of messages, the latest ones last.
MOST_DELETED = 10_000  # No conversation goes on for so long.
TAKEN = "memory-taken"  # The hash of what the memory started with.
ITS_CHAT = re.compile(r"-(\d+)\.md$")
# `<!-- notes -->` in the memory are for the owner. In the conversation, the engine leaves them out.
NOTE = re.compile(r"<!--.*?-->", re.DOTALL)

CLAUDE_MD = f"""\
Raven writes this file again at each start, so never save anything in it.

# How the owner writes

@{MEMORY}/{VOICE}

# About the owner

@{MEMORY}/{FACTS}
"""


def _mark(known: Known) -> str:
    """Without the names, because a person can change theirs."""
    its = [known.voice, known.facts, [[each.chat, each.files] for each in known.people]]
    return sha256(json.dumps(its, sort_keys=True).encode()).hexdigest()


class MemoryFolder:
    def __init__(self, folder: Path) -> None:
        """`folder` is the volume of the agent."""
        self._folder = folder
        self._memory = folder / "work" / MEMORY
        self._memory.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        write_whole(self._memory.parent / "CLAUDE.md", CLAUDE_MD)
        for half in self._memory.rglob(".*.new"):  # From a stop in the middle. Nothing else would ever look at it.
            half.unlink()

    @property
    def is_there(self) -> bool:
        return self._memory.is_dir() and any(self._memory.iterdir())

    def take(self, known: Known) -> Took:
        """Start the memory with this. If there is one already, nothing changes, because Claude has written in it since."""
        taken, its = self._folder / TAKEN, _mark(known)
        if self.is_there:
            return Took.BEFORE if taken.exists() and taken.read_text() == its else Took.NO
        write_whole(taken, its)  # Before the memory, so that a stop in between does no harm.
        new = self._empty("memory.new")
        write_whole(new / VOICE, known.voice)
        write_whole(new / FACTS, known.facts)
        names = {person.chat: f"{_plain(person.name)}-{person.chat}" for person in known.people}
        for person in known.people:
            write_whole(new / f"{names[person.chat]}.md", _in_one(person))
        write_whole(new / INDEX, "".join(f"- [{name}]({name}.md)\n" for name in names.values()))
        self._rename(new, self._memory)  # One step, so there is all of it or nothing.
        return Took.NOW

    def all(self) -> Memory:
        found = []
        for path in sorted(self._memory.rglob("*.md")):
            if path.is_file() and not path.is_symlink():
                its_chat = ITS_CHAT.search(path.name)
                name, text = str(path.relative_to(self._memory)), path.read_bytes().decode(errors="replace")
                found.append(MemoryFile(name=name, text=text, chat=int(its_chat[1]) if its_chat else None))
        return Memory(files=found)

    def of(self, chat: int) -> str:
        """What Raven knows about this person, for a side session. Empty if that is nothing."""
        return "\n\n".join(file.text for file in self.all().files if file.chat == chat)

    def replace(self, chat: int, old: str, new: str, name: str = "") -> bool:
        """Write the whole text about one person, and nothing else. `old` is what `of` gave to whoever made the new text.
        False if it says something else by now: then nothing changes, and the new text has to be made again. Also false if
        there is no memory yet, because `take` would leave out the old one then. `name` is only for a new person."""
        if not self.is_there or self.of(chat) != old:
            return False
        names = [file.name for file in self.all().files if file.chat == chat] or [f"{_plain(name)}-{chat}.md"]
        if new != old or names[1:]:
            write_whole(self._memory / names[0], new)
        for more in names[1:]:  # Their text was in `old`.
            (self._memory / more).unlink()
        self._into_index(names[0])  # Also if a stop came before it the last time.
        return True

    def _into_index(self, name: str) -> None:
        index = self._memory / INDEX
        text = index.read_bytes().decode(errors="replace") if index.exists() else ""
        if name not in text:
            line = f"- [{PurePath(name).stem}]({name})\n"
            write_whole(index, f"{text}{line}" if not text or text.endswith("\n") else f"{text}\n{line}")

    def text(self, name: str) -> str:
        """Of one file, such as the voice. Empty if there is none."""
        return next((file.text for file in self.all().files if file.name == name), "")

    # --- what must go, because a message was edited or deleted: see `side_sessions/correct.py` ---

    def naming(self, numbers: Collection[int]) -> list[MemoryFile]:
        """The files of anyone that name one of these messages."""
        return [file for file in self.all().files if names(file.text, numbers)]

    def rewrite(self, name: str, old: str, new: str) -> bool:
        """Write one file, whoever it is about. False if it isn't `old` any more: then nothing changes."""
        if self.text(name) != old:
            return False
        write_whole(self._memory / name, new)
        return True

    def forget_person(self, chat: int) -> bool:
        """Their file goes, and their line in the index. False if there was neither."""
        old = self.text(INDEX)
        # The index first: after a stop, the file still says whom to forget.
        new = "".join(line for line in old.splitlines(keepends=True) if not re.search(rf"-{chat}(?:\.md\b|\])", line))
        if new != old:
            write_whole(self._memory / INDEX, new)
        files = [file.name for file in self.all().files if file.chat == chat]
        for name in files:
            (self._memory / name).unlink()
        return bool(files) or new != old

    def never_again(self, deleted: Sequence[int]) -> None:
        """These messages were deleted. The conversation can still know what they said until `/clear`, and Claude can write it
        down once more, so `take_out_deleted` looks for them from now on."""
        there = self._deleted()
        if new := [each for each in deleted if each not in there]:
            write_whole(self._folder / DELETED, json.dumps([*there, *new][-MOST_DELETED:]))

    def take_out_deleted(self) -> list[int | None]:
        """Take out each entry that names a deleted message. Returns whose files had one. None is a file of nobody."""
        deleted, found = {*self._deleted()}, list[int | None]()
        for file in self.naming(deleted) if deleted else []:
            write_whole(self._memory / file.name, cleaned(file.text, deleted))
            found.append(file.chat)
        return found

    def _deleted(self) -> list[int]:
        path = self._folder / DELETED
        return [int(each) for each in json.loads(path.read_bytes())] if path.exists() else []

    def copy_if_due(self, now: datetime) -> None:
        """Once each night. The copy of the night before goes when the new one is whole."""
        copy = self._folder / f"{COPY}{(now - NIGHT_ENDS).date()}"
        if self.is_there and not copy.exists():
            new = self._empty("copy.new")
            shutil.copytree(self._memory, new, symlinks=True, dirs_exist_ok=True)
            self._rename(new, copy)
        if copy.exists():
            for old in self._folder.glob(f"{COPY}*"):
                if old != copy:
                    shutil.rmtree(old)

    def _empty(self, name: str) -> Path:
        """A new folder, also if a stop left one."""
        new = self._folder / name
        shutil.rmtree(new, ignore_errors=True)
        new.mkdir(mode=0o700)
        return new

    @staticmethod
    def _rename(folder: Path, to: Path) -> None:
        folder.replace(to)
        parent = os.open(to.parent, os.O_RDONLY)
        try:
            os.fsync(parent)
        finally:
            os.close(parent)


def without_notes(text: str) -> tuple[str, list[str]]:
    """What a side session may see of a file, and the notes in it."""
    return NOTE.sub("", text), NOTE.findall(text)


def with_notes(text: str, notes: Sequence[str]) -> str:
    """Claude doesn't know of them, and they must not go."""
    return "\n".join([*filter(None, [text.rstrip()]), *notes, ""]) if notes else text


def cleaned(text: str, numbers: Collection[int]) -> str:
    """Without each entry, and each of the owner's `<!-- notes -->`, that names one of these messages."""
    return without(NOTE.sub(lambda note: "" if names(note[0], numbers) else note[0], text), numbers)


def _plain(name: str) -> str:
    """People choose their own names, and this one is a part of a path and in the index. So it has only letters and digits."""
    return "-".join(re.findall(r"[^\W_]+", name.casefold()))[:LONGEST_NAME].strip("-") or "someone"


def _in_one(person: Person) -> str:
    """The files of a person in one, letter for letter. The one that Claude always read comes first."""
    files = sorted(person.files.items(), key=lambda each: (each[0] != INDEX, each[0]))
    return "\n".join(text if name == INDEX else f"## {name}\n\n{text}" for name, text in files)
