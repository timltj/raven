"""If Telegram lets the app write to a person now, and what the owner reads if it doesn't."""

from collections.abc import Callable

from raven.chats.store import ChatStore
from raven.core.app_state import AppState
from raven.core.clock import DAY, MINUTE
from raven.core.events import By, NoSend

# Telegram refuses a message more than 24 hours after the last one of the person. The rest is for a slow tap.
OPEN_FOR = DAY - 5 * MINUTE

BECAUSE = {
    NoSend.OLD_CARD: "This card is old, so I sent nothing.",
    NoSend.CHAT_CHANGED: "The chat has changed since this draft, so I sent nothing. Look at the chat first.",
    NoSend.NOT_CONNECTED: "I can't send this, because I'm disconnected from your account.",
    NoSend.NO_RIGHT: "I can't send this, because the right to reply is off in Telegram's settings for me.",
    NoSend.TOO_LATE: "I can't send this. Telegram lets me write only in the 24 hours after a message from the person.",
}


class SendPermission:
    def __init__(self, app: AppState, chats: ChatStore, clock: Callable[[], float]) -> None:
        self._app = app
        self._chats = chats
        self._clock = clock

    def why_not(self, chat: int) -> NoSend | None:
        """None if a send is possible."""
        connection = self._app.now.connection
        if connection is None or not connection.is_enabled:
            return NoSend.NOT_CONNECTED
        if not connection.can_reply:
            return NoSend.NO_RIGHT
        last = max((each.at for each in self._chats.messages(chat) if each.by is By.PERSON), default=0)
        return NoSend.TOO_LATE if self._clock() >= last + OPEN_FOR else None
