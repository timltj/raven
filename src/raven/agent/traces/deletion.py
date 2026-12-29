"""What must go from the traces: the words of a message that was edited or deleted, what the owner asked to forget, and
what was on a sticker of a pack that they removed.

The loop notes it here, on the disk and before the words change anywhere else. So no stop loses it. The thread of
`mlflow_exporter.py` then deletes the traces, and does it before it sends a new one. In doubt, a trace more goes.

Each time that something is forgotten gets the next number. Work for Claude has the number of its start (`Traces.number`), and
its trace gets in only if nothing of its chats was forgotten since then. So the trace of a run that goes on during a deletion
never gets there. The time wouldn't do: a clock can jump. What the conversation still knows after that can get into a new
trace: see `agent/traces/traces.py`.

The first number of a note is a random one. So if the note is lost, or traces were off, nothing from before fits to it.

The note has only numbers and the codes of the log.
"""

from collections.abc import Callable
from enum import StrEnum
from pathlib import Path
from secrets import randbits
from threading import RLock
from typing import Self

from pydantic import model_validator

from raven.agent.traces.trace import ALL, Trace
from raven.core.events import Kind
from raven.core.storage import Record, StateFile

# The kinds of the traces of the conversation. An older Raven had the second one. MLflow deletes the last of them after 30 days.
CONVERSATION = (Kind.CONVERSATION.value, "assistant")


class What(StrEnum):
    CHAT = "chat"
    CONVERSATION = "conversation"
    EVERYTHING = "everything"

    @classmethod
    def _missing_(cls, value: object) -> What | None:
        """In the note of an older Raven."""
        return cls.CONVERSATION if value == "assistant" else None


class Which(Record):
    """The traces that go: those of one chat, those of the conversation, or all."""

    what: What
    chat: str = ""  # Its code in the log.

    @model_validator(mode="after")
    def _names_a_chat(self) -> Self:
        """Every trace has an empty code in it, so without this a mistake would delete all of them."""
        if bool(self.chat) != (self.what is What.CHAT):
            raise ValueError("a chat needs its code, and nothing else has one")
        return self

    def has(self, trace: Trace) -> bool:
        if self.what is What.CHAT:
            return self.chat in trace.chats or ALL in trace.chats
        return self.what is What.EVERYTHING or trace.kind in CONVERSATION


class Gone(Record):
    """Something was forgotten. Each `Which` is in the note once, with its latest number."""

    which: Which
    number: int
    waits: bool = True  # MLflow hasn't deleted it yet.


class Note(Record):
    number: int  # The latest one.
    gone: list[Gone]


class Deletion:
    """The loop calls the first part, and the thread that sends the traces the second one."""

    def __init__(self, path: Path, code_of: Callable[[int], str], is_on: bool) -> None:
        """`code_of` gives what stands for a chat in the log. With `is_on=False` there are no traces, and so nothing to note."""
        self._code_of = code_of
        self._lock = RLock()
        self.wake: Callable[[], object] = lambda: None  # The thread, so that it deletes at once.
        self._file: StateFile[Note] | None = None
        self.is_new = is_on and not path.exists()  # There were no traces until now, or nobody noted what had to go.
        self.was_damaged = False
        self._has_deleted = False
        if is_on:
            self._file = StateFile(path, Note(number=randbits(62) + 1, gone=[]))
            self.was_damaged = self._file.was_damaged
            if self.is_new or self.was_damaged:
                self.everything()
        else:
            path.unlink(missing_ok=True)

    # --- in the loop ---

    def chat(self, chat: int, with_conversation: bool = False) -> None:
        """Words of this chat are forgotten. `with_conversation`: it can know them without having read the chat, because the
        owner typed them, or because they are the name on its list of the chats."""
        its = Which(what=What.CHAT, chat=self._code_of(chat))
        self._note([its, *([Which(what=What.CONVERSATION)] if with_conversation else [])])

    def everything(self) -> None:
        """Every run can have had it, such as what is on a sticker."""
        self._note([Which(what=What.EVERYTHING)])

    def _note(self, which: list[Which]) -> None:
        if self._file is None:
            return
        with self._lock:
            now, number = self._file.now, self._file.now.number + 1
            is_all = any(each.what is What.EVERYTHING for each in which)
            others = [] if is_all else [each for each in now.gone if each.which not in which]
            self._file.change(number=number, gone=[*others, *(Gone(which=each, number=number) for each in which)])
        self.wake()

    @property
    def number(self) -> int:
        """For work that starts now. Without traces, it means nothing."""
        return self._file.now.number if self._file else 0

    def has_deleted(self) -> bool:
        """If something was deleted since the last call."""
        with self._lock:
            has, self._has_deleted = self._has_deleted, False
            return has

    # --- in the thread of the traces ---

    def allows(self, trace: Trace) -> bool:
        """If nothing in this trace is gone by now. A higher number than the latest one is from another note."""
        with self._lock:
            if self._file is None:
                return True
            now = self._file.now
            since = (each.which for each in now.gone if trace.as_of < each.number)
            return trace.as_of <= now.number and not any(each.has(trace) for each in since)

    def delete(self, delete: Callable[[Which], object], is_sure: bool = True) -> None:
        """Delete all that waits. If it fails, it still waits. So it does if a trace could still come (`is_sure`)."""
        if self._file is None:
            return
        for each in [each for each in self._file.now.gone if each.waits]:
            delete(each.which)
            with self._lock:
                gone = self._file.now.gone
                if is_sure and each in gone:  # Else it was noted again meanwhile, with another number.
                    done = each.with_new(waits=False)
                    self._file.change(gone=[done if one == each else one for one in gone])
                    self._has_deleted = True

    @property
    def waits(self) -> bool:
        return self._file is not None and any(each.waits for each in self._file.now.gone)
