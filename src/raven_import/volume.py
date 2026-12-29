"""The data folder of Raven, before Raven has ever run on it."""

from collections.abc import Iterator, Sequence
from contextlib import contextmanager
from pathlib import Path

from raven.chats.state import Message
from raven.chats.store import ChatStore
from raven.cli import only_one_run
from raven.core.app_state import AppState
from raven.core.log import Log
from raven.core.schema_version import mark_data
from raven.core.storage import DamagedError, write_lines
from raven.settings import Settings
from raven_import.errors import RefusedError
from raven_import.notes import NOT_FILLED, NotesFile

HAS_RUN = "Raven has already started once, so nothing more can come in."
NOT_WHOLE = "The step fill or again stopped before its end. Do it again first."
BROKEN = "A file in the volume raven-data is damaged. Delete that volume, and begin again with the step fill."


class Volume:
    def __init__(self, data: Path, settings: Settings) -> None:
        self.data = data
        self.settings = settings
        self.app = AppState(data)
        # The log of the app would say more than counts. What goes wrong here comes as an error.
        self.log = Log(lambda line: None, lambda: 0, self.app.now.secret)
        self.chats = ChatStore(data, self.app, settings.messages_kept, self.log)
        self.notes = NotesFile(data)
        if self.app.was_damaged:  # Its secret is gone, and the marks of the surnames need it.
            raise RefusedError(BROKEN)
        if self.app.now.read_at:
            raise RefusedError(HAS_RUN)

    def write_history(self, chat: int, messages: Sequence[Message]) -> None:
        """All messages of a chat at once. They can be more than the app keeps: it cuts them at the next one."""
        write_lines(self.chats.folder(chat) / "history.jsonl", messages)

    def kept(self, messages: Sequence[Message]) -> Sequence[Message]:
        """The ones that Raven keeps: the latest."""
        return messages[-self.settings.messages_kept :]

    def has_memory(self, chat: int) -> bool:
        return any(self.chats.memory(chat).glob("*"))

    def unread(self) -> list[int]:
        """The chats that Claude has still to read, the longest one first, and last the ones that it couldn't read."""
        notes = self.notes.now.chats
        if not all(each.is_stored for each in notes.values()):
            raise RefusedError(NOT_WHOLE)
        chats = [chat for chat, each in notes.items() if not each.reading and self.chats.exists(chat)]
        return sorted(chats, key=lambda chat: (notes[chat].gave_up, -len(self.chats.messages(chat)), chat))


@contextmanager
def open_volume(data: Path, settings: Settings) -> Iterator[Volume]:
    """Neither the app nor another step may use it at the same time."""
    if not data.is_dir():
        raise RefusedError(NOT_FILLED)
    with only_one_run(data):
        mark_data(data)
        try:
            yield Volume(data, settings)
        except DamagedError:
            raise RefusedError(BROKEN) from None
