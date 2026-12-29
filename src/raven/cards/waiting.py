"""Which chats wait for the owner. The inbox and the digest both use this."""

from collections.abc import Sequence
from dataclasses import dataclass

from raven.chats.state import ChatState, Message
from raven.core.events import By, Shows


@dataclass(frozen=True)
class Waiting:
    urgent: bool
    since: (
        int | None
    )  # When the person wrote first after the owner's last message. None if only the owner wants to write.


def waiting(state: ChatState, messages: Sequence[Message]) -> Waiting | None:
    """A chat waits if it has a card, or if Claude has still to look at what the person wrote. Nobody waits for a
    reaction, and the app can't see if the owner added it."""
    unanswered: list[Message] = []
    for message in reversed(messages):
        if message.by is By.OWNER:
            break
        unanswered.append(message)
    if (state.card is None or state.card.shows is Shows.REACTION) and (state.due_at is None or not unanswered):
        return None
    return Waiting(bool(state.card and state.card.urgent), unanswered[-1].at if unanswered else None)
