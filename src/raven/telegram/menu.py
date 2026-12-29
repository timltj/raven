"""Telegram's menu button in the owner's chat with the bot, and the name of the bot.

The menu only shows the commands. Whose words count is decided in `access.py`. The app works without it, so no error here
stops anything.
"""

from collections.abc import Callable

from raven.core import events as E
from raven.core.app_state import AppState
from raven.core.clock import MINUTE
from raven.core.log import Log
from raven.telegram.api import Telegram, TelegramError, TelegramRejectedError

COMMANDS = {
    "inbox": "Who's waiting",
    "memory": "What I remember about someone",
    "stickers": "Your sticker packs",
    "status": "If everything works",
    "help": "What you can do",
    "settings": "My model, tools and thinking",
    "clear": "Start fresh, and empty this chat",
}
RETRY = 5 * MINUTE
TOO_MANY_CALLS = 429


class Menu:
    def __init__(self, telegram: Telegram, app: AppState, clock: Callable[[], float], log: Log) -> None:
        self._telegram = telegram
        self._app = app
        self._clock = clock
        self._log = log
        self._next_try: float | None = 0  # None once it worked, or if another try can't help.

    def set_up(self) -> None:
        """Once after each start, when the bot knows its owner."""
        if self._next_try is None or self._clock() < self._next_try:
            return
        self._next_try = None
        try:
            self._call_telegram()
        except TelegramError as error:
            if not isinstance(error, TelegramRejectedError) or error.code == TOO_MANY_CALLS:
                self._next_try = self._clock() + RETRY
            self._log.event(E.MENU_NOT_SET)

    def _call_telegram(self) -> None:
        owner = self._app.now.owner
        commands = [{"command": name, "description": text} for name, text in COMMANDS.items()]
        self._telegram.call("setMyCommands", commands=commands, scope={"type": "chat", "chat_id": owner})
        self._telegram.call("setChatMenuButton", chat_id=owner, menu_button={"type": "commands"})
        for scope in ("all_private_chats", "default"):  # A stranger sees no commands.
            self._telegram.call("deleteMyCommands", scope={"type": scope})
        name = self._telegram.call("getMe")["username"]
        if name != self._app.now.bot:
            self._app.change(bot=name)
