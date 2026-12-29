"""Whom the app obeys: the owner's paired account, and the connection to it."""

import hmac
import secrets
from collections.abc import Callable
from typing import Any

from raven.core import events as E
from raven.core.app_state import AppState, Connection, Step
from raven.core.clock import DAY, is_night
from raven.core.log import Log
from raven.telegram.api import Telegram, TelegramRejectedError
from raven.telegram.bot_chat import CONNECTION, BotChat
from raven.telegram.rich_text import lines, title

Json = dict[str, Any]

IS_ON = lines(title("Connected"), "When someone writes to you and needs a reply, a card comes here.")
IS_OFF = lines(title("Disconnected"), "I get no messages from your account. Connect me again in Telegram's settings.")


class Access:
    def __init__(
        self,
        telegram: Telegram,
        app: AppState,
        bot_chat: BotChat,
        clock: Callable[[], float],
        log: Log,
        say: Callable[[str], object],
    ) -> None:
        """`say` prints a line beside the log, only for the pairing code: no event can hold it."""
        self._telegram = telegram
        self._app = app
        self._bot_chat = bot_chat
        self._clock = clock
        self._log = log
        self._strangers: set[str] = set()
        self._code = secrets.token_hex(5)
        if app.now.owner is None:
            log.event(E.PAIRING_WAITS)
            say(f"To pair your account, send this code to your bot: {self._code}")

    # --- the bot chat ---

    def is_from_owner(self, update: Json) -> bool:
        """If a message or a tap in a chat with the bot is theirs. The code pairs, and is no message."""
        what = update.get("callback_query") or update["message"]
        sender = what["from"]["id"]
        if "message" in update and what["chat"]["type"] != "private":
            return False
        if self._app.now.owner is None:
            if "message" in update:
                self._pair(what)
            return False
        if sender != self._app.now.owner:
            self._log.event(E.STRANGER_IGNORED)
            return False
        return not ("message" in update and self._is_code(what))  # They can send it twice by mistake.

    def _is_code(self, message: Json) -> bool:
        code = message.get("text", "").removeprefix("/start").strip()
        return hmac.compare_digest(code.encode(), self._code.encode())

    def _pair(self, message: Json) -> None:
        """Only the person who can read the terminal knows the code."""
        if not self._is_code(message):
            self._log.event(E.WRONG_CODE)
            return
        self._app.change(owner=message["from"]["id"], welcome=Step.NONE)
        self._app.know_owner(message["from"])
        self._log.event(E.ACCOUNT_PAIRED)

    # --- the connection ---

    def on_connection(self, connection: Json) -> None:
        """The owner connected the bot, disconnected it, or changed its rights."""
        if self._app.now.owner is None:
            return
        if connection["user"]["id"] != self._app.now.owner:
            self._log.event(E.FOREIGN_CONNECTION)
            return
        before = self._app.now.connection
        now = self._keep(connection)
        is_news = before is None or before.is_enabled != now.is_enabled
        if is_news and now.is_enabled and self._app.now.welcome is None:  # Else the welcome says it.
            self._tell_connected()

    def tell(self) -> None:
        """Say that the bot is disconnected, and again each day while that lasts, because Telegram's auto-delete can
        have taken the message."""
        connection, told_at, now = self._app.now.connection, self._app.now.disconnected_told_at, int(self._clock())
        if connection is None or self._app.now.welcome is not None:
            return
        if connection.is_enabled:
            if told_at:  # The status found out, and no update said it.
                self._tell_connected()
        elif now - told_at >= DAY:
            self._bot_chat.put(CONNECTION, IS_OFF, sound=not is_night(now))
            self._app.change(disconnected_told_at=now)

    def _tell_connected(self) -> None:
        self._bot_chat.put(CONNECTION, IS_ON, sound=not is_night(self._clock()))
        self._app.change(disconnected_told_at=0)

    def is_owners(self, connection_id: str) -> bool:
        """If an update from a chat came through a connection to the owner's account."""
        if self._app.now.owner is None or connection_id in self._strangers:
            return False
        if (known := self._app.now.connection) and connection_id == known.id:
            return True
        try:
            connection = self._telegram.call("getBusinessConnection", business_connection_id=connection_id)
        except TelegramRejectedError as error:
            if error.code != 400:
                raise
            return False
        if connection["user"]["id"] != self._app.now.owner:
            self._strangers.add(connection_id)
        self.on_connection(connection)
        return connection_id not in self._strangers

    def check(self) -> Connection | None:
        """The connection as Telegram knows it now, for the status. None if there is none."""
        if (known := self._app.now.connection) is None:
            return None
        try:
            return self._keep(self._telegram.call("getBusinessConnection", business_connection_id=known.id))
        except TelegramRejectedError as error:
            if error.code != 400:
                raise
            return None

    def _keep(self, connection: Json) -> Connection:
        self._app.know_owner(connection["user"])
        rights = connection.get("rights") or {}
        now = Connection(
            id=connection["id"],
            is_enabled=connection["is_enabled"],
            can_reply=bool(rights.get("can_reply")),
            can_read=bool(rights.get("can_read_messages")),
        )
        if now != self._app.now.connection:
            self._app.change(connection=now)
            if now.is_enabled:
                self._log.event(E.CONNECTED, can_reply=now.can_reply, can_read=now.can_read)
            else:
                self._log.event(E.DISCONNECTED)
        return now
