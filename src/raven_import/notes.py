"""What the import must know from one step to the next. It is in the volume until the last step."""

from pathlib import Path

from raven.core.storage import Record, read_whole, write_whole
from raven_import.attachments import Count
from raven_import.errors import RefusedError

NOT_FILLED = "Nothing has come in yet, or the import is over."


class Reading(Record):
    """What the reading of a chat by Claude took."""

    messages: int
    seconds: float
    cost: float  # In dollars at list price.


class Chat(Record):
    """A chat that comes in."""

    is_stored: bool = True  # All of its messages from the export are there, for Claude to read.
    attachments: Count = Count()  # That came in with it.
    reading: Reading | None = None  # None until Claude has read it.
    gave_up: bool = False  # Claude couldn't read it. The app itself learns from the latest messages then.


class Notes(Record):
    export: str  # Its id, so that no other one is deleted at the end.
    chats: dict[int, Chat] = {}
    is_told: bool = False  # The first chats are read, so the owner knows what the rest takes.
    export_is_gone: bool = False  # All but its first file, which only says which export it is.


class NotesFile:
    def __init__(self, data: Path) -> None:
        self._path = data / "import.json"
        self._now = read_whole(self._path, Notes)

    @property
    def exists(self) -> bool:
        return self._now is not None

    @property
    def now(self) -> Notes:
        if self._now is None:
            raise RefusedError(NOT_FILLED)
        return self._now

    def write(self, notes: Notes) -> None:
        write_whole(self._path, notes.model_dump_json())
        self._now = notes

    def change(self, **values: object) -> None:
        self.write(self.now.with_new(**values))

    def change_chat(self, number: int, **values: object) -> None:
        self.change(chats={**self.now.chats, number: self.now.chats[number].with_new(**values)})

    def delete(self) -> None:
        self._path.unlink(missing_ok=True)
        self._now = None
