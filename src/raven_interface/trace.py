"""What the bot needs for the trace of an answer or of a side session. It comes with the `End`.

The agent has a shell and reads what strangers wrote, so it can't reach MLflow: whoever can write there can also read all
traces. So it only says what happened, and the bot writes the trace.
"""

from typing import Any

from raven_interface.work import Sent

CHATS = "/chats"  # In the container of the agent: a file for each chat, and an index. See `container/compose.yaml`.
CLAUDE = "Claude"  # The name of a step in which Claude itself works. All others have the name of their tool.


class Step(Sent):
    """What Claude thought and wrote at once, or one call of a tool. All times are in nanoseconds since 1970."""

    id: str
    within: str = ""  # The step of the subagent that did this.
    name: str
    began: int
    ended: int
    given: Any = None  # What the tool got. Claude itself got all that is before.
    result: Any = None  # Of a file that somebody attached, never more than the kind and the size.
    failed: bool = False
    tokens: dict[str, int] = {}


class Trace(Sent):
    session: str
    model: str
    effort: str
    began: int
    ended: int
    instructions: str  # Ours, without those of the SDK.
    asked: list[str]  # All that Claude got for this, as it got it.
    steps: list[Step]
    is_whole: bool = True  # False if the agent or the engine stopped in an earlier try. Nobody knows what it did there.
