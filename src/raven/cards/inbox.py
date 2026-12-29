"""The inbox: the chats that wait for the owner, the urgent ones first, then the one that waits longest. It needs no
Claude."""

import sys
from collections.abc import Callable
from itertools import groupby

from raven.cards.cards import Cards
from raven.cards.waiting import Waiting, waiting
from raven.chats.store import ChatStore
from raven.core.clock import length
from raven.core.events import Button
from raven.telegram.bot_chat import MENU, BotChat
from raven.telegram.pagination import TO_HELP, arrows, one_page
from raven.telegram.rich_text import RichText, bold, lines, paragraphs, title

ROOM = 3000  # Telegram takes 4096, and the digest says more than this.
WHO = lines(title("Who's waiting"), "Tap a name to get the card.")
NOBODY = lines(title("Nobody's waiting"), "When someone needs a reply, their name will be here.")
NO_CARD = "There is no card for this chat now. If Claude still writes one, it comes by itself."


class Inbox:
    def __init__(self, chats: ChatStore, cards: Cards, bot_chat: BotChat, clock: Callable[[], float]) -> None:
        self._chats = chats
        self._cards = cards
        self._bot_chat = bot_chat
        self._clock = clock

    def show(self) -> None:
        self._show(0, None)

    def on_page(self, values: list[str], message: int) -> str:
        self._show(int(values[0]), message)
        return ""

    def on_card(self, values: list[str], message: int) -> str:
        """The owner tapped a name. The card comes to the end of the chat, right below this page."""
        chat = int(values[0])
        return "" if self._chats.exists(chat) and self._cards.bring(chat) else NO_CARD

    def _show(self, page: int, message: int | None) -> None:
        found, names = self._found(), self._chats.names()
        shown, page, count = one_page(found, page)
        rows = [
            [(f"{'Urgent: ' if each.urgent else ''}{self._line(names[chat], each)}", f"{Button.CARD}:{chat}")]
            for each, chat in shown
        ]
        rows += [*arrows(page, count, Button.INBOX), TO_HELP]
        self._bot_chat.put(MENU, WHO if found else NOBODY, rows, message=message)

    def count(self) -> int:
        """How many chats wait."""
        return len(self._found())

    def text(self) -> RichText:
        """Who waits and since when, or nothing. For the digest."""
        found = self._found()
        names = self._chats.names() if found else {}
        text, left = RichText(), len(found)
        for urgent, group in groupby(found, key=lambda each: each[0].urgent):
            head = bold("Urgent" if urgent else "Needs a reply")
            for number, (each, chat) in enumerate(group):
                line = self._line(names[chat], each)
                more = lines(text, line) if number else paragraphs(text, lines(head, line))
                if more.units > ROOM:
                    return lines(text, f"and {left} more")
                text, left = more, left - 1
        return text

    def _found(self) -> list[tuple[Waiting, int]]:
        found = [
            (each, chat)
            for chat in self._chats.all()
            if (each := waiting(self._chats.state(chat), self._chats.messages(chat)))
        ]
        return sorted(found, key=_order)

    def _line(self, name: str, each: Waiting) -> str:
        return name if each.since is None else f"{name}, {length(int(self._clock()) - each.since)}"


def _order(found: tuple[Waiting, int]) -> tuple[bool, int, int]:
    since = found[0].since
    return not found[0].urgent, sys.maxsize if since is None else since, found[1]
