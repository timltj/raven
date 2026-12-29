"""`/memory`: what Raven knows about the owner and about each person, only to read. To change something, the
owner types it, and it goes into the conversation.

The agent has the memory, so each page is a call to it, and comes a moment after the tap. If a stop loses one, the owner
taps again.
"""

from collections.abc import Callable
from collections.abc import Set as AbstractSet
from dataclasses import dataclass
from hashlib import blake2b

from raven.agent.client import AgentClient
from raven.agent.scheduler import NextRun
from raven.chats.store import ChatStore
from raven.core.events import Button
from raven.memory.notes import as_notes
from raven.telegram.bot_chat import MENU, BotChat
from raven.telegram.links import break_links
from raven.telegram.pagination import MOST, TO_HELP, arrows, one_page, pages
from raven.telegram.rich_text import RichText, lines, paragraphs, plain, title
from raven_interface.work import FACTS, INDEX, VOICE, Memory, MemoryFile

LOOK = -2  # In place of the id of a chat, for the scheduler.
WHOSE = lines(title("Memory"), "Tap a name to see what I remember. If something is wrong or missing, just tell me.")
IS_AWAY = lines(title("I can't open my memory right now"), "Please try again in a moment.")
NOTHING = "Nothing yet."
TITLES = {VOICE: "How you write", FACTS: "About you", INDEX: "List of my files"}


@dataclass(frozen=True)
class Page:
    """What the owner wants to see. Without a file, it is the list."""

    message: int | None  # The one that they tapped on.
    number: int = 0
    file: str = ""  # See `_key`.


class MemoryPage:
    """A `Source` of runs. Each one asks the agent for the memory, for one page."""

    def __init__(self, client: AgentClient, chats: ChatStore, bot_chat: BotChat, clock: Callable[[], float]) -> None:
        self._client = client
        self._chats = chats
        self._bot_chat = bot_chat
        self._clock = clock
        self._wanted: Page | None = None
        self._is_running = False
        self._open: tuple[int, int] | None = None  # The message that shows a person now, and the number of the chat.

    # --- what the owner does ---

    def show(self) -> None:
        self._wanted = Page(None)

    def on_list(self, values: list[str], message: int) -> str:
        self._wanted = Page(message, int(values[0]))
        return ""

    def on_open(self, values: list[str], message: int) -> str:
        self._wanted = Page(message, int(values[1]) if len(values) > 1 else 0, values[0])
        return ""

    def news(self) -> list[str]:
        """For the conversation: whom the owner means with "forget the part about the job"."""
        if self._open and self._bot_chat.is_in(MENU, self._open[0]):
            return [f"In /memory, the owner has the page of the person of chat {self._open[1]} open."]
        return []

    # --- the runs ---

    def next_due(self) -> float | None:
        return self._clock() if self._wanted and not self._is_running else None

    def next_run(self, busy: AbstractSet[int]) -> NextRun | None:
        if self._wanted is None or self._is_running:
            return None
        page, self._wanted, self._is_running = self._wanted, None, True

        def finish(memory: Memory) -> None:
            self._show(page, memory)
            self._is_running = False

        def fail(_: BaseException) -> None:
            self._put(page, IS_AWAY, [TO_HELP])
            self._is_running = False

        return NextRun(LOOK, ask=self._client.memory, finish=finish, fail=fail)

    # --- the pages ---

    def _put(self, page: Page, text: RichText, rows: list[list[tuple[str, str]]]) -> None:
        self._open = None
        self._bot_chat.put(MENU, text, rows, message=page.message)

    def _show(self, page: Page, memory: Memory) -> None:
        files = self._in_order(memory)
        at = next((at for at, file in enumerate(files) if _key(file) == page.file), None)
        if at is None:  # Also if the file is gone since.
            shown, number, count = one_page(files, 0 if page.file else page.number)
            rows = [[(self._title(file), f"{Button.MEMORY}:{_key(file)}:0")] for file in shown]
            self._put(page, WHOSE, [*rows, *arrows(number, count, Button.PEOPLE), TO_HELP])
            return
        file = files[at]
        text = break_links(file.text)  # Claude can have written one, and one tap would open it.
        parts = pages(plain(text) if file.name in TITLES else as_notes(text)) or [plain(NOTHING)]
        number = min(max(page.number, 0), len(parts) - 1)
        rows = [
            *arrows(number, len(parts), f"{Button.MEMORY}:{_key(file)}"),
            [("‹ All of my memory", f"{Button.PEOPLE}:{at // MOST}")],
        ]
        self._put(page, paragraphs(title(self._title(file)), parts[number]), rows)
        if file.chat is not None and (message := self._bot_chat.place(MENU)):
            self._open = message, file.chat

    def _in_order(self, memory: Memory) -> list[MemoryFile]:
        """The owner, the people with the latest message first, and then what else Claude keeps."""
        latest = {chat: max((each.at for each in self._chats.messages(chat)), default=0) for chat in self._chats.all()}

        def place(file: MemoryFile) -> tuple[int, int, str]:
            if file.chat is not None:
                return 2, -latest.get(file.chat, 0), file.name
            return {VOICE: 0, FACTS: 1, INDEX: 4}.get(file.name, 3), 0, file.name

        return sorted(memory.files, key=place)

    def _title(self, file: MemoryFile) -> str:
        if file.chat is not None and self._chats.exists(file.chat):
            return self._chats.name(file.chat)
        return TITLES.get(file.name, file.name.removesuffix(".md"))


def _key(file: MemoryFile) -> str:
    """Stands for the file in a button, where a long name has no room."""
    return blake2b(file.name.encode(), digest_size=8).hexdigest() if file.chat is None else str(file.chat)
