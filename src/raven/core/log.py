"""The log: one line for each event.

No private text can get in. A field is a small number, yes or no, or a `Word` of the app, and everything else is
refused. So don't make a `Word` from something that you read. A chat is a short code, and an error gives its type and
its places in the code.

Only the loop may use it, and never the thread of a run.
"""

import re
import secrets
import traceback
from collections.abc import Callable
from hashlib import blake2b
from pathlib import Path

from raven.core.clock import local
from raven.core.events import Event, Severity, Word

Field = int | float | bool | Word
MOST = 10_000_000  # A phone number or the id of an account can be a number too, and is higher.
RUN_ID = re.compile(r"[0-9a-f]{6}")
PLACES = 3  # Of an error.


class NotLoggableError(Exception):
    """A bug: something that is no number, yes or no, or word of the app was on its way to the log."""


class Log:
    def __init__(
        self,
        write: Callable[[str], object],
        clock: Callable[[], float],
        secret: str,
        lowest: Severity = Severity.DEBUG,
        on_error: Callable[[Event], object] = lambda event: None,
    ) -> None:
        """`on_error` hears of each error, also if `lowest` keeps it out of the log."""
        self._write = write
        self._clock = clock
        self._secret = secret
        self._lowest = lowest
        self._on_error = on_error
        self._chat: int | None = None
        self.run_id = ""

    def in_run(self, chat: int | None, run_id: str = "") -> Log:
        """A log for one run of Claude: all of its events have the same id. Without an id, it is a new run.
        The conversation is about no chat."""
        if run_id and not RUN_ID.fullmatch(run_id):
            raise NotLoggableError("this is no id of a run")
        log = Log(self._write, self._clock, self._secret, self._lowest, self._on_error)
        log._chat, log.run_id = chat, run_id or secrets.token_hex(3)
        return log

    def code_of(self, chat: int) -> str:
        """What stands for a chat in the log. The details of `/status` say who it is."""
        return blake2b(str(chat).encode(), key=self._secret.encode()[:64], digest_size=3).hexdigest()

    def event(
        self, event: Event, *, chat: int | None = None, error: BaseException | None = None, **fields: Field
    ) -> None:
        parts = [f"{name}={_written(name, value)}" for name, value in fields.items()]
        if error is not None:
            parts += [f"error={type(error).__name__}", f"at={_places(error)}"]
        if (chat := self._chat if chat is None else chat) is not None:
            parts.insert(0, f"chat={self.code_of(chat)}")
        if self.run_id:
            parts.insert(0, f"run={self.run_id}")
        if event.severity >= self._lowest:
            time = f"{local(int(self._clock())):%Y-%m-%d %H:%M:%S}"
            code = f"[{event.code}]"
            line = f"{time}  {event.severity.name:<7}  {code:<12}  {event.name:<18}  {' '.join(parts)}"
            self._write(line.rstrip())
        if event.severity >= Severity.ERROR:
            self._on_error(event)


def _written(name: str, value: object) -> str:
    if isinstance(value, bool):
        return "yes" if value else "no"
    if isinstance(value, Word):
        return value.value
    if isinstance(value, int | float) and abs(value) < MOST:
        return str(value if isinstance(value, int) else round(value, 4 if abs(value) < 1 else 2))
    raise NotLoggableError(f"the field {name} has a value of the type {type(value).__name__}")


def _places(error: BaseException) -> str:
    """Where in the code it happened, the last place first. The text of an error can quote a chat."""
    frames = traceback.extract_tb(error.__traceback__)[-PLACES:]
    return ",".join(f"{Path(frame.filename).name}:{frame.lineno}" for frame in reversed(frames)) or "unknown"
