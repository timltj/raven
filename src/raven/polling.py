"""The updates from Telegram, and the number of the next one.

Telegram forgets an update when the app asks for a higher number. So the number is written after everything that an
update changes, and an update that comes twice changes nothing. A tap is the other way round: it can do something that
must not happen twice, so the number is written first. A tap also waits until no message is left to read, because a
newer message can make it wrong.
"""

from collections.abc import Callable
from typing import Any

from raven.core import events as E
from raven.core.app_state import AppState
from raven.core.clock import DAY
from raven.core.log import Log
from raven.message_handler import MessageHandler
from raven.telegram.access import Access
from raven.telegram.api import Telegram, TelegramError
from raven.telegram.bot_chat import BotChat, Do

Json = dict[str, Any]

FROM_CHATS = ("business_message", "edited_business_message", "deleted_business_messages")
SETS_AUTO_DELETE = "message_auto_delete_timer_changed"  # Telegram reports it as a message without a word.
STOPS = "stopped_message_generation"  # A tap on the button of a preview.
KINDS = ["message", "callback_query", STOPS, "business_connection", *FROM_CHATS]
BATCH = 100  # Telegram gives no more at once.
# Telegram keeps an update for a day. After a week without any, it picks the next number at random, and that can be a
# lower one. So an old number is of no use, and could hide new messages.
NUMBER_HOLDS = 2 * DAY


class Polling:
    def __init__(
        self,
        telegram: Telegram,
        app: AppState,
        access: Access,
        incoming: MessageHandler,
        bot_chat: BotChat,
        clock: Callable[[], float],
        log: Log,
    ) -> None:
        self._telegram = telegram
        self._app = app
        self._access = access
        self._incoming = incoming
        self._bot_chat = bot_chat
        self._clock = clock
        self._log = log
        self._to_do: list[Do] = []  # Taps and commands of the owner, until no message is left to read.

    def read(self, seconds: int) -> bool:
        """Read the updates, for which Telegram may wait this long. False if there are more."""
        now = int(self._clock())
        number = self._app.now.next_update if self._app.now.read_at > now - NUMBER_HOLDS else 0
        updates = self._telegram.call("getUpdates", offset=number, allowed_updates=KINDS, timeout=seconds)
        to_do, owner_at = [], self._app.now.owner_at
        for update in updates:
            if SETS_AUTO_DELETE in update.get("message", {}):
                continue
            if left := self._take(update):
                to_do.append(left)
                owner_at = now
        if updates:
            number = updates[-1]["update_id"] + 1
        if updates or now - self._app.now.read_at > DAY / 24:  # Not at each step, to spare the disk.
            self._app.change(next_update=number, read_at=now, owner_at=owner_at)
        self._to_do += to_do  # Only now, or an error above would do them twice.
        if len(updates) >= BATCH:
            return False
        while self._to_do:
            self._do(self._to_do.pop(0))
        return True

    def _take(self, update: Json) -> Do | None:
        """Store what an update changes, and return what is left to do: something for each message and tap of the owner in
        the bot chat, and nothing for all else."""
        try:
            if "callback_query" in update or "message" in update:
                if not self._access.is_from_owner(update):
                    return None
                if query := update.get("callback_query"):
                    return lambda: self._bot_chat.on_tap(query)
                return self._bot_chat.take(update["message"])
            if stopped := update.get(STOPS):
                is_owners = stopped["chat"]["id"] == self._app.now.owner
                return (lambda: self._bot_chat.on_stop(stopped["draft_id"])) if is_owners else None
            if "business_connection" in update:
                self._access.on_connection(update["business_connection"])
                return None
            for kind, take in zip(
                FROM_CHATS,
                (self._incoming.on_message, self._incoming.on_edited, self._incoming.on_deleted),
                strict=True,
            ):
                if kind in update and self._access.is_owners(update[kind]["business_connection_id"]):
                    take(update[kind])
        except TelegramError, OSError:
            raise  # Nothing is read then, and all of it comes again.
        except Exception as error:
            self._log.event(E.UPDATE_UNREADABLE, error=error)
            self._incoming.on_unreadable(next((update[kind] for kind in FROM_CHATS if update.get(kind)), {}))
        return None

    def _do(self, do: Do) -> None:
        try:
            do()
        except TelegramError, OSError:
            raise
        except Exception as error:
            self._log.event(E.WORK_FAILED, error=error)
