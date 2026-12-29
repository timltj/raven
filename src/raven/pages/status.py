"""`/status`: one verdict first, and then what it rests on. If something doesn't work, the owner reads only that: what it
is, what happens to their drafts and what they can do.

`Details` has what helps to read the log: the traces, the last error, and which code is which person.
"""

from collections.abc import Callable

from raven.agent.client import AgentClient
from raven.agent.health import IS_AWAY, STOPS_ALL, Health, Problem
from raven.agent.traces.trace_log import Mlflow
from raven.chats.store import ChatStore
from raven.core.app_state import AppState
from raven.core.clock import local, moment
from raven.core.events import Button
from raven.core.log import Log
from raven.telegram.access import Access
from raven.telegram.api import TelegramError
from raven.telegram.bot_chat import MENU, BotChat
from raven.telegram.pagination import TO_HELP, arrows
from raven.telegram.rich_text import RichText, bold, code, lines, paragraphs, plain, title

MOST = 20  # Codes on a page. Telegram takes 4096 characters and shows at most 100 parts with a look.
DISCONNECTED = Problem(
    "I'm not connected to your chats",
    plain(
        "I get no messages, so no new drafts come, and Send doesn't work. In Telegram, open Settings, then Chat "
        "Automation. Add this bot, choose your chats, and allow it to reply."
    ),
)
NO_RIGHT = Problem(
    "I can't send your drafts",
    plain(
        "The right to reply is off. Drafts still come, but without Send. In Telegram, open Settings, then Chat "
        "Automation, and allow this bot to reply."
    ),
)
UNCLEAR = Problem(
    "I can't check the connection to your chats",
    plain("Telegram gave no clear answer. Drafts may come late. Send /status again in a minute."),
)
TRACES_ON = "on, and MLflow answers"
TRACES_MISSING = "on, but MLflow doesn't answer. New traces get lost until it does. Everything else works as before."
NOT_TRIED = "I don't know yet if Claude works again"


class Status:
    def __init__(
        self,
        app: AppState,
        client: AgentClient,
        chats: ChatStore,
        waiting: Callable[[], int],
        bot_chat: BotChat,
        access: Access,
        health: Health,
        mlflow: Mlflow | None,
        clock: Callable[[], float],
        log: Log,
    ) -> None:
        """`waiting` says how many chats wait for the owner."""
        self._app = app
        self._client = client
        self._chats = chats
        self._waiting = waiting
        self._bot_chat = bot_chat
        self._access = access
        self._health = health
        self._mlflow = mlflow
        self._clock = clock
        self._log = log

    def show(self) -> None:
        self._show(None)

    def on_open(self, values: list[str], message: int) -> str:
        self._show(message)
        return ""

    def on_details(self, values: list[str], message: int) -> str:
        """The codes are in their own order, so that the owner finds one from the log."""
        codes = sorted((self._log.code_of(chat), name) for chat, name in self._chats.names().items())
        count = max(1, -(-len(codes) // MOST))
        page = min(max(int(values[0]), 0), count - 1)
        shown = [code(each) + f" {name}" for each, name in codes[page * MOST : (page + 1) * MOST]]
        text = paragraphs(
            title("Details"),
            None if page else self._facts(),
            lines(bold("Codes in the log"), *shown) if shown else None,
        )
        rows = [*arrows(page, count, Button.DETAILS), [("‹ Status", Button.STATUS.value)]]
        self._bot_chat.put(MENU, text, rows, message=message)
        return ""

    def _show(self, message: int | None) -> None:
        connection = self._connection()
        claude = self._claude() if (is_there := self._client.is_there()) else None
        problems = [each.told for each in (connection, claude) if each] + ([] if is_there else [IS_AWAY])
        text = paragraphs(*problems) if problems else self._all_good()
        rows = [[("Who's waiting", f"{Button.INBOX}:0"), ("Details", f"{Button.DETAILS}:0")], TO_HELP]
        self._bot_chat.put(MENU, text, rows, message=message)

    def _connection(self) -> Problem | None:
        try:
            connection = self._access.check()
        except TelegramError:
            return UNCLEAR
        if connection is None or not connection.is_enabled:
            return DISCONNECTED
        return None if connection.can_reply else NO_RIGHT

    def _claude(self) -> Problem | None:
        if why := self._health.problem:
            return STOPS_ALL[why]
        told = self._app.now.trouble
        if self._health.is_known or not told:
            return None
        # The owner still has the message about it, and since the start nothing showed if it is over.
        before = next((problem.title for why, problem in STOPS_ALL.items() if why.value == told), "It didn't work")
        return Problem(
            NOT_TRIED,
            plain(f"Before my last start: {before}. Drafts come again if it works. To try it now, ask me something."),
        )

    def _all_good(self) -> RichText:
        at, count = self._health.answered_at, self._waiting()
        return paragraphs(
            title("All good"),
            lines(
                bold("Telegram") + ": connected, can reply",
                bold("Claude") + (f": last answer {self._time(at)}" if at else ": not asked since my last start"),
                bold("Waiting for you") + f": {f'{count} chat{"s" if count > 1 else ""}' if count else 'nobody'}",
            ),
        )

    def _time(self, at: int) -> str:
        is_today = local(at).date() == local(int(self._clock())).date()
        return f"{local(at):%H:%M}" if is_today else moment(at)

    def _facts(self) -> RichText:
        error = self._app.now.last_error
        traces = "off" if self._mlflow is None else TRACES_ON if self._mlflow.answers() else TRACES_MISSING
        return lines(
            bold("Traces") + f": {traces}",
            bold("Last error") + (f": {error.code} {error.name}, {moment(error.at)}" if error else ": none"),
        )
