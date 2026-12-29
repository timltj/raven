"""The text that Telegram shows in an empty chat with the bot.

Anyone can find a bot and read this, so it names nobody. Before the pairing it is all that the bot says. The app works
without it, so no error here stops anything.
"""

from collections.abc import Callable

from raven.core import events as E
from raven.core.app_state import AppState
from raven.core.log import Log
from raven.telegram.api import Telegram, TelegramError, TelegramRejectedError
from raven.telegram.menu import RETRY, TOO_MANY_CALLS

# Telegram takes 512 characters.
NOT_PAIRED = (
    "I'm Raven, a private assistant for the Telegram chats of one person. I draft replies in their style, and nothing "
    "goes out until they tap Send.\n\n"
    "Is this your bot? Run ./raven logs in the folder of Raven. It shows a pairing code. Send me that code."
)
PAIRED = "This bot is private. It works for one person, and answers nobody else."


class Description:
    def __init__(self, telegram: Telegram, app: AppState, clock: Callable[[], float], log: Log) -> None:
        self._telegram = telegram
        self._app = app
        self._clock = clock
        self._log = log
        self._done = ""  # The text that Telegram has, or will never take.
        self._next_try = 0.0

    def set_up(self) -> None:
        """Once after each start, and once after the pairing."""
        text = NOT_PAIRED if self._app.now.owner is None else PAIRED
        if text == self._done or self._clock() < self._next_try:
            return
        try:
            if self._telegram.call("getMyDescription")["description"] != text:
                self._telegram.call("setMyDescription", description=text)
        except TelegramError as error:
            self._log.event(E.DESCRIPTION_NOT_SET)
            if not isinstance(error, TelegramRejectedError) or error.code == TOO_MANY_CALLS:
                self._next_try = self._clock() + RETRY
                return
        self._done = text
