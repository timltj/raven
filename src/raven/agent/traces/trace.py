"""The trace of a run: what Claude got, each step with its time, the answer and the cost. And what became of its draft.

It has the real text, so it goes only to the MLflow of the owner (`mlflow_exporter.py`), and never to the log.
"""

from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any

from raven.core.events import Why
from raven_interface.trace import CLAUDE

Json = dict[str, Any]
ALL = "all"  # In place of the codes of the chats, if nobody knows which ones a run read.


@dataclass(frozen=True)
class Step:
    """What Claude thought and wrote at once, or one call of a tool. All times are in nanoseconds since 1970."""

    name: str
    began: int
    ended: int
    given: Any = None  # What the tool got. Claude itself got all that is before.
    result: Any = None
    failed: bool = False
    tokens: Mapping[str, int] = field(default_factory=dict[str, int])
    id: str = ""
    within: str = ""  # The id of the step of the subagent that did this.

    @property
    def is_claude(self) -> bool:
        return self.name == CLAUDE


@dataclass(frozen=True)
class Trace:
    kind: str
    why: str  # Why it gave no answer, as in the log. Empty if it gave one.
    run: str  # The code in the log, so that a line there leads here.
    chats: tuple[str, ...]  # The codes of all chats whose words can be in here, or only `ALL`.
    as_of: int  # The number of its work. See `deletion.py`.
    session: str
    model: str
    effort: str
    began: int
    ended: int
    instructions: str
    about: str  # The list of the traces shows it.
    request: Json
    answer: Any
    steps: tuple[Step, ...]
    tokens: Mapping[str, int]
    cost: float  # In dollars at list price.


@dataclass(frozen=True)
class Feedback:
    """What became of a draft. `cards/outcomes.py` has the words, and none of them is the owner's."""

    run: str  # The one that made it.
    value: str
    how: str  # How the app knows it.


@dataclass(frozen=True)
class Refused:
    """The run failed for the app. Often only the app knows it: Claude gave an answer, and nobody can use it."""

    run: str
    why: Why  # As in the log.
