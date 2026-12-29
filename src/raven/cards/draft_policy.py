"""The rules for when Claude looks at a chat for a card, and if its answer still counts.

They only decide, without Telegram and without a disk. `replies.py` stores what follows first, and then does it.
"""

from collections.abc import Sequence

from raven.chats.state import ChatState, Message
from raven.core.clock import DAY
from raven.core.events import By, Dropped

START_LOOKS_BACK = 7 * DAY
FIRST_LOOKS_BACK = (
    DAY  # At the first start of all, every chat is new, and the owner shouldn't get a card for each of them.
)


def starts_at(state: ChatState) -> int | None:
    """When Claude looks at the chat next. None if nothing is due, or if the memory must be right first."""
    return None if state.fix else state.due_at


def has_to_look(state: ChatState, messages: Sequence[Message], version: str, first_start_at: int) -> bool:
    """Once the chat is due: if there is something for Claude to look at. `version`: the one of these messages."""
    if _is_left_out(state, messages, first_start_at):
        return False
    waits = bool(messages) and (messages[-1].by is By.PERSON or state.card is not None)
    return waits and state.judged != version


def has_to_look_at_start(
    state: ChatState, messages: Sequence[Message], version: str, now: int, first_start_at: int
) -> bool:
    """After a start: if the person waits, and Claude hasn't looked at the chat as it is now. An older chat stays as it is."""
    if state.due_at is not None or not messages:
        return False
    person_waits = messages[-1].by is By.PERSON and messages[-1].at > now - START_LOOKS_BACK
    return person_waits and has_to_look(state, messages, version, first_start_at)


def _is_left_out(state: ChatState, messages: Sequence[Message], first_start_at: int) -> bool:
    """If the chat waited too long already at the first start of all. It gets no card until the person writes again
    or the owner asks, whatever else happens to it."""
    return state.card is None and bool(messages) and messages[-1].at < first_start_at - FIRST_LOOKS_BACK


def why_dropped(read: str, version: str | None, has_newer_card: bool = False) -> Dropped | None:
    """Why an answer of Claude doesn't count any more, or None if it does. `read` is the version of the messages that Claude
    read, and `version` the one that they have now: None if the chat is gone."""
    if version is None:
        return Dropped.CHAT_GONE
    if version != read:
        return Dropped.CHAT_CHANGED
    return Dropped.NEWER_CARD if has_newer_card else None
