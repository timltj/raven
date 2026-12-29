"""What became of a draft: sent, changed or not used. It goes to the trace of the run that made it, if traces are on.

The owner can also copy a draft and write in the chat themselves. Then only their words show what they did with it.
"""

import re
from collections.abc import Callable
from difflib import SequenceMatcher
from enum import Enum

from raven.agent.traces.trace import Feedback
from raven.chats.state import Card, label
from raven.chats.store import ChatStore
from raven.core.events import Shows
from raven.telegram.bot_chat import REFUSED

CLOSE = 0.6  # So much of the words of both must be the same, in the same order.
WORD = re.compile(r"\w+")


class Became(Enum):
    """What the owner did with a draft, in one word, and how the app knows it. Only the words here go to MLflow."""

    SENT = "sent", "The owner tapped Send."
    SENT_PARTLY = "sent", "The owner tapped Send, but not all of it went out at once."
    SENT_UNCLEAR = "sent", "The owner tapped Send, and nobody knows if all of it arrived."
    SAME_WORDS = "sent", "The owner wrote the same words in the chat."
    CLOSE_WORDS = "changed", "The owner wrote words in the chat that are close to it."
    ASKED = "changed", "The owner asked for a change, so a new card took its place."
    OTHER_WORDS = "not used", "The owner wrote something else in the chat."
    REPLACED = "not used", "The chat went on, so a new card took its place."
    NOT_NEEDED = "not used", "Claude looked again and saw no need for a reply."
    DISMISSED = "not used", "The owner tapped Dismiss."
    CHAT_GONE = "not used", "The chat was deleted."
    NEVER_SHOWN = "not used", "The owner never saw it, because the chat went on."


class Outcomes:
    def __init__(
        self,
        chats: ChatStore,
        keep: Callable[[Feedback], object] | None,
        hear: Callable[[int, Became], object] = lambda chat, became: None,
    ) -> None:
        """`keep` must not wait for anything. Without it, traces are off. `hear` gets the chat of each card that the owner
        saw and that is gone, whatever it showed."""
        self._chats = chats
        self._hear = hear
        self._keep = keep

    def tell(self, chat: int, card: Card | None, became: Became) -> None:
        """Call it once the card is gone from the state of its chat. Only a draft has a trace that gets it."""
        if card is None:
            return
        was_seen = card.message not in (None, REFUSED)
        if was_seen:
            self._hear(chat, became)
        if self._keep is None or card.shows is not Shows.DRAFT:
            return
        ignored = became in (Became.REPLACED, Became.NOT_NEEDED)
        self._keep(_feedback(card.run, Became.NEVER_SHOWN if ignored and not was_seen else became))

    def never_shown(self, run: str) -> None:
        """Its draft came too late, and never was a card."""
        if self._keep:
            self._keep(_feedback(run, Became.NEVER_SHOWN))

    def by_hand(self, chat: int, card: Card, text: str) -> Became:
        """The owner wrote this in the chat while the card was there. `text` is without private details, as it is stored."""
        parts = [self._chats.redact(chat, each) for each in parts_of(card)]
        whole = "\n\n".join(parts)
        if text.split() == whole.split():
            return Became.SAME_WORDS
        closest = max(_closeness(text, each) for each in (whole, *parts))
        return Became.CLOSE_WORDS if closest >= CLOSE else Became.OTHER_WORDS


def _feedback(run: str, became: Became) -> Feedback:
    value, how = became.value
    return Feedback(run, value, how)


def parts_of(card: Card) -> list[str]:
    """What goes out, in words, one for each message."""
    return [each if isinstance(each, str) else label(each.emoji) for each, _ in card.parts]


def _closeness(one: str, other: str) -> float:
    first, second = WORD.findall(one.casefold()), WORD.findall(other.casefold())
    return SequenceMatcher(None, first, second, autojunk=False).ratio() if first and second else 0.0
