"""The folders of the chats. One folder for each chat, with Telegram's id as its name:

    history.jsonl   the latest messages, one on each line
    state.json      see `state.py`
    attachments/    those that the import brought in. See `imported_attachments.py`
    memory/         the first memory from the import, until the agent has it. See `raven/memory/migration.py`

A file is read again only when it is another one (`FileCache`), so what a method returns is what is on the disk. Only the
loop may use this.
"""

import os
import shutil
from collections.abc import Callable, Sequence
from collections.abc import Set as AbstractSet
from functools import cache
from hashlib import blake2b
from pathlib import Path

from raven.chats.attachments import file_of
from raven.chats.imported_attachments import keep_only
from raven.chats.state import ChatState, Message
from raven.core import events as E
from raven.core.app_state import AppState
from raven.core.log import Log
from raven.core.redaction import Surnames, has_letters, redact
from raven.core.storage import DamagedError, FileCache, read_lines, read_whole, write_lines, write_whole

UNKNOWN = "Someone"
GONE = ".gone-"  # A folder that is being deleted.


class ChatStore:
    def __init__(self, data: Path, app: AppState, kept: int, log: Log) -> None:
        """`kept`: at most so many of the latest messages of a chat are here. The older ones are only in Telegram."""
        self.kept = kept
        self._root = data / "chats"
        self._app = app
        self._log = log
        self._surnames = Surnames(app.now.secret)
        # Each step asks for these of every chat, many times. To make a path takes longer than to look at its file.
        self._state_path = cache(lambda chat: self.folder(chat) / "state.json")
        self._history_path = cache(lambda chat: self.folder(chat) / "history.jsonl")
        self._states = FileCache(lambda path: read_whole(path, ChatState))
        self._messages = FileCache(lambda path: read_lines(path, Message))
        self._versions = FileCache(_version_of)
        self._root.mkdir(mode=0o700, parents=True, exist_ok=True)
        for left in self._root.glob(f"{GONE}*"):  # A stop came in the middle of a deletion.
            shutil.rmtree(left, ignore_errors=True)

    # --- the paths ---

    @property
    def root(self) -> Path:
        return self._root

    def folder(self, chat: int) -> Path:
        return self._root / str(chat)

    def memory(self, chat: int) -> Path:
        return self.folder(chat) / "memory"

    # --- the state ---

    def all(self) -> list[int]:
        with os.scandir(self._root) as folders:  # Each step calls this often, and `glob` takes several times as long.
            return sorted(
                int(each.name)
                for each in folders
                if each.name.isdecimal() and os.path.exists(os.path.join(each.path, "state.json"))
            )

    def exists(self, chat: int) -> bool:
        return self._state_path(chat).exists()

    def state(self, chat: int) -> ChatState:
        try:
            return self._states.get(self._state_path(chat)) or ChatState(name=UNKNOWN)
        except DamagedError:
            self._log.event(E.FILE_DAMAGED, chat=chat)
            return self._write(chat, ChatState(name=UNKNOWN))

    def change(self, chat: int, **values: object) -> ChatState:
        """Change some fields of the state, in one step."""
        return self._write(chat, self.state(chat).with_new(**values))

    def _write(self, chat: int, state: ChatState) -> ChatState:
        self._states.forget(self._state_path(chat))
        write_whole(self._state_path(chat), state.model_dump_json())
        return state

    # --- the messages ---

    def messages(self, chat: int) -> list[Message]:
        """The oldest first."""
        try:
            return [*self._messages.get(self._history_path(chat))]
        except DamagedError:
            self._log.event(E.FILE_DAMAGED, chat=chat)
            return []

    def with_files(self, messages: Sequence[Message]) -> list[Message]:
        """The same messages, but those from before the app was connected say too that they had an attachment."""
        return [each.with_new(file=file_of(each, self.first_start_at)) for each in messages]

    @property
    def first_start_at(self) -> int:
        """When the app first looked at its chats."""
        return self._app.now.first_start_at

    def put(self, chat: int, message: Message) -> None:
        """Store a message under its number, or its new words. If there are too many, a tenth of them goes at once. So the first
        one stays the same for a while, and Claude's service can keep what the drafts of this chat begin with."""
        others = [each for each in self.messages(chat) if each.id != message.id]
        messages = sorted([*others, message], key=lambda each: each.id)
        if len(messages) > self.kept:
            messages = messages[-(self.kept - self.kept // 10) :]
        self._write_history(chat, messages)

    def remove(self, chat: int, numbers: set[int]) -> None:
        self._write_history(chat, [each for each in self.messages(chat) if each.id not in numbers])

    def cut(self) -> None:
        """At a start: a chat of the import that Claude didn't read has more messages than are kept."""
        for chat in self.all():
            if len(messages := self.messages(chat)) > self.kept:
                self._write_history(chat, messages[-self.kept :])

    def _write_history(self, chat: int, messages: list[Message]) -> None:
        # The attachments first: after a stop in between, the same update comes again and does the rest.
        files = [each.file for each in messages if each.file]
        keep_only(self.folder(chat), {number for file in files for number in (file.id, file.preview)})
        self._forget_history(chat)
        write_lines(self._history_path(chat), messages)

    def _forget_history(self, chat: int) -> None:
        self._messages.forget(self._history_path(chat))
        self._versions.forget(self._history_path(chat))

    def version(self, chat: int) -> str:
        """Tells if the messages are still the same. It changes with each new, edited or deleted one."""
        return self._versions.get(self._history_path(chat))

    def delete(self, chat: int) -> None:
        """Delete the folder, with all that is in it."""
        self._states.forget(self._state_path(chat))  # Its words don't stay in the memory of the program either.
        self._forget_history(chat)
        gone = self._root / f"{GONE}{chat}"
        shutil.rmtree(gone, ignore_errors=True)
        self.folder(chat).replace(gone)
        shutil.rmtree(gone, ignore_errors=True)
        self._log.event(E.CHAT_DELETED, chat=chat)

    # --- the person ---

    def know(self, chat: int, first_name: str, last_name: str, username: str | None) -> None:
        """Follow the name of the person. The first call makes the folder. The username is only for the owner and for
        the link to the chat: it can have the surname in it, so it never becomes the name."""
        is_new = not self.exists(chat)
        before = ChatState(name=UNKNOWN) if is_new else self.state(chat)
        marks = {*before.surnames, *self._surnames.marks(last_name, first_name)}
        marks -= {*self._surnames.marks(first_name)}  # The import, or an earlier name, can have had it as a surname.
        name = redact(first_name, self._surnames.among(marks)).strip()
        if not has_letters(name):  # Such as "." or an emoji.
            name = before.name
        now = before.model_copy(update={"name": name, "username": username, "surnames": sorted(marks)})
        if is_new or now != before:
            self._write(chat, now)
        if is_new:
            self._log.event(E.CHAT_STARTED, chat=chat)

    def redact(self, chat: int, text: str, messages: AbstractSet[str] = frozenset()) -> str:
        """Remove private details from a text about this chat, also the surnames of the person and of the owner.
        `messages`: see `redaction.py`."""
        marks = [*self.state(chat).surnames, *self._app.now.owners_surnames]
        return redact(text, self._surnames.among(marks), messages)

    def scrub_for_all(self, text: str) -> str:
        """The same for a text that can be about anyone."""
        return redact(text, self._is_surname())

    def _is_surname(self) -> Callable[[str], bool]:
        marks = {mark for chat in self.all() for mark in self.state(chat).surnames}
        return self._surnames.among([*marks, *self._app.now.owners_surnames])

    def names(self) -> dict[int, str]:
        """The name of each chat for the owner. See `names_of`."""
        return names_of({chat: self.state(chat) for chat in self.all()})

    def name(self, chat: int) -> str:
        return self.names()[chat]


def _version_of(history: Path) -> str:
    try:
        return blake2b(history.read_bytes(), digest_size=8).hexdigest()
    except FileNotFoundError:
        return ""


def names_of(states: dict[int, ChatState], for_claude: bool = False) -> dict[int, str]:
    """If several chats have the same name, or one has none, it also says which one it is. The id decides who someone
    is, and never the name. Claude gets no username. The owner gets both marks, so they know whom Claude means."""
    same: dict[str, list[int]] = {}
    for chat, state in states.items():
        same.setdefault(_plain(state.name), []).append(chat)
    found = {}
    for chat, state in states.items():
        others = [each for each in same[_plain(state.name)] if each != chat]
        # People choose their own names, so one can look like someone else's name with the mark.
        if others or state.name == UNKNOWN or {"@", "…"} & set(state.name):
            mark = _end_of(chat, others)
            if state.username and not for_claude:
                mark = f"@{state.username}, {mark}"
            found[chat] = f"{state.name} ({mark})"
        else:
            found[chat] = state.name
    return found


def _end_of(chat: int, others: list[int]) -> str:
    own, count = str(chat), 2
    while count < len(own) and any(str(other).endswith(own[-count:]) for other in others):
        count += 1
    return f"…{own[-count:]}"


def _plain(name: str) -> str:
    return " ".join(name.split()).casefold()
