"""How a message of a chat looks to Claude, wherever it reads one."""

from typing import Any

from raven.chats.state import Message
from raven.core.clock import written
from raven.core.events import By


def message_for_claude(message: Message) -> dict[str, Any]:
    """A message as every run sees it. The number is Telegram's: with it, Claude can name the message.

    `by` is a fixed word of the app and never a name, because people choose their own: someone could take the
    owner's."""
    by = "person" if message.by is By.PERSON else "owner, not their words" if message.not_their_words else "owner"
    return {"number": message.id, "by": by, "at": written(message.at), "text": message.text}
