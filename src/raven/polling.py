"""The updates from Telegram, and the number of the next one.

Telegram forgets an update when the app asks for a higher number. So the number is written after everything that an
update changes, and an update that comes twice changes nothing. A tap is the other way round: it can do something that
must not happen twice, so the number is written first. A tap also waits until no message is left to read, because a
newer message can make it wrong.

The call for updates waits in a thread of its own, so that the loop can do something else before one comes. Telegram would
make a short wait longer: to 3 seconds, if the call before began less than 3 seconds ago.
"""

from collections.abc import Callable
from concurrent.futures import Future, wait
from functools import partial
from threading import Event
from time import monotonic
from typing import Any

from raven.agent.scheduler import RunBeside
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
# For so long, Telegram holds the call until there is an update. It answers at once if there is one, so a longer wait only saves
# calls. But if the host sleeps in one, nobody answers it any more, and the bot hears nothing until its time is up.
POLL_SECONDS = 10
ARRIVES_WITHIN = 1  # Seconds until Telegram surely has it. Before that, an update can wait there.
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
        run_beside: RunBeside,
        wake: Event,
    ) -> None:
        """`wake` is set when something beside the loop is done, and so also when the call for updates is."""
        self._telegram = telegram
        self._app = app
        self._access = access
        self._incoming = incoming
        self._bot_chat = bot_chat
        self._clock = clock
        self._log = log
        self._run_beside = run_beside
        self._wake = wake
        self._to_do: list[Do] = []  # Taps and commands of the owner, until no message is left to read.
        self._has_more = True  # Also at the start: what came while the app was off.
        self._asked: Future[list[Json]] | None = None
        self._asked_at = (0.0, 0.0)

    def read(self, seconds: float) -> bool:
        """Read the updates. Without one, this waits for that long at most, or until something else is done. False if there
        are more."""
        asked = self._asked = self._asked or self._ask()
        self._wait(asked, seconds)
        self._wake.clear()
        if asked.done():
            self._asked = None
            self._has_more = True  # Also if this one failed: then nobody knows what is left there.
            # An answer that took too long is from before a sleep of the host, and more can have come since then.
            self._has_more = self._store(asked.result()) or self._waited() > 2 * POLL_SECONDS
        while self._to_do and not self._has_more:
            self._do(self._to_do.pop(0))
        return not self._has_more

    def _ask(self) -> Future[list[Json]]:
        self._asked_at = (monotonic(), self._clock())
        return self._run_beside(
            partial(
                self._telegram.call,
                "getUpdates",
                offset=self._number,
                allowed_updates=KINDS,
                timeout=0 if self._has_more else POLL_SECONDS,
            )
        )

    def _wait(self, asked: Future[list[Json]], seconds: float) -> None:
        """While Telegram holds the call, no message is left to read there, so the loop can do something else."""
        if self._has_more:
            wait([asked])
        elif not asked.done():
            self._wake.wait(seconds)
            waited = self._waited()
            if waited < ARRIVES_WITHIN:
                wait([asked], ARRIVES_WITHIN - waited)
            elif waited > POLL_SECONDS:  # It should be over. Maybe the connection is dead, and messages wait.
                wait([asked])

    def _waited(self) -> float:
        """How many seconds ago the call began. Only the clock knows of a sleep of the host."""
        began, began_at = self._asked_at
        return max(monotonic() - began, self._clock() - began_at)

    @property
    def _number(self) -> int:
        app = self._app.now
        return app.next_update if app.read_at > self._clock() - NUMBER_HOLDS else 0

    def _store(self, updates: list[Json]) -> bool:
        """What they change. True if there are more."""
        now, number = int(self._clock()), self._number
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
        return len(updates) >= BATCH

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
