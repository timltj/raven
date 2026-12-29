"""The cards that the conversation makes, and what it hears about all cards.

What comes from the agent is only a proposal. It becomes a card like every other one, with the same checks, and only a tap
of the owner sends it. What goes to the agent about a card has no word of a person, except for a card to which the owner
replies.
"""

from collections.abc import Sequence

from raven.cards.cards import NO_STICKER, Cards
from raven.cards.draft_policy import why_dropped
from raven.cards.draft_requests import as_answer
from raven.cards.outcomes import Became
from raven.cards.replies import Replies
from raven.cards.send_permission import SendPermission
from raven.chats.allowed_links import links_of
from raven.chats.owner_profile import OwnerProfile
from raven.chats.state import OldCard
from raven.chats.store import ChatStore
from raven.core import events as E
from raven.core.events import Dropped, NoSend, Shows
from raven.core.log import Log
from raven.telegram.bot_chat import REFUSED
from raven_interface.events import Card
from raven_interface.work import OnCard

# What Claude hears of its own card.
SHOWN = "The owner has the card now. Nothing was sent: only the owner can do that, with a tap."
NO_CARD = "This chat has no card now."
NO_CHAT = "There is no card, because Raven has no chat with this number. index.json has all of them."
CHANGED = (
    "There is no card, because this isn't the newest version of the chat. Read its file again, and then show the card."
)
EMPTY = (
    "There is no card, because nothing in it can be shown, or it is too long. All parts of a draft together have at most "
    "2500 characters."
)
LINK_BROKEN = "A link in it doesn't open, because neither the owner nor the person wrote it."
STICKER_MISSING = "It is without the sticker, because Raven has none like that."
NO_BUTTON = {
    NoSend.TOO_LATE: "It has no Send, because this person last wrote more than a day ago. The owner can copy the text.",
    NoSend.NOT_CONNECTED: "It has no Send, because Raven isn't connected to the owner's account.",
    NoSend.NO_RIGHT: "It has no Send, because Raven has no right to reply in Telegram's settings.",
}
# What it hears with the owner's next words.
IS_THERE = "The owner has a card for chat {chat}: {shows}."
IS_VOID = "The card for chat {chat} is void, because the chat has changed since."
IN_WORDS = {
    Shows.DRAFT: "a draft",
    Shows.QUESTION: "a question to them",
    Shows.NO_DRAFT: "that there is no draft",
    Shows.NOT_SURE: "that nobody knows if a message arrived",
    Shows.REACTION: "a reaction that they could add",
}
BY_HAND = "The owner wrote in chat {chat} themselves, so its card is gone."
REPLACED = "A newer card for chat {chat} took the place of the one before."
WHAT_BECAME = {
    Became.SENT: "The owner sent the card for chat {chat}.",
    Became.SENT_PARTLY: "The owner tapped Send for chat {chat}, but only a part of the card went out.",
    Became.SENT_UNCLEAR: "The owner tapped Send for chat {chat}, and nobody knows if all of the card arrived.",
    Became.SAME_WORDS: BY_HAND,
    Became.CLOSE_WORDS: BY_HAND,
    Became.OTHER_WORDS: BY_HAND,
    Became.ASKED: REPLACED,
    Became.REPLACED: REPLACED,
    Became.DISMISSED: "The owner dismissed the card for chat {chat}.",
    Became.NOT_NEEDED: "The card for chat {chat} is gone, because no reply is needed.",
    Became.CHAT_GONE: "Chat {chat} was deleted, and its card too.",
}


def what_became(chat: int, became: Became) -> str:
    return WHAT_BECAME[became].format(chat=chat)


class AgentCards:
    def __init__(
        self, chats: ChatStore, cards: Cards, replies: Replies, can_send: SendPermission, shared: OwnerProfile, log: Log
    ) -> None:
        self._chats = chats
        self._cards = cards
        self._replies = replies
        self._can_send = can_send
        self._shared = shared
        self._log = log

    def show(self, run: str, card: Card, typed: Sequence[str]) -> str:
        """Show it to the owner, and return what Claude hears of it. `typed` are the words of the owner that led to it."""
        chat = card.chat
        version = self._chats.version(chat) if chat in self._chats.all() else None
        if dropped := why_dropped(card.version, version):  # Claude doesn't know what the person wrote or took back.
            return NO_CHAT if dropped is Dropped.CHAT_GONE else CHANGED
        links = links_of(self._chats, chat, self._shared.voice(), self._shared.facts(), *typed)
        if (answer := as_answer(card, links)) is None:
            return EMPTY
        shown = self._replies.show_from_agent(chat, run, answer)
        if shown is None:
            return EMPTY if answer.shows else NO_CARD
        said = [SHOWN]
        if links.broken:
            self._log.in_run(chat, run).event(E.LINK_BROKEN, count=links.broken)
            said.append(LINK_BROKEN)
        if NO_STICKER in shown.note:
            said.append(STICKER_MISSING)
        if shown.shows is Shows.DRAFT and (why := self._can_send.why_not(chat)):
            said.append(NO_BUTTON[why])
        return " ".join(said)

    def replied_to(self, message: int) -> OnCard | None:
        """What the owner replies to, if this message of their bot chat is about a chat."""
        if (chat := self._cards.chat_of(message)) is None:
            return None
        card = self._chats.state(chat).card
        assert card
        to_change = self._cards.asks_change(chat, message)
        return OnCard(chat=chat, shows=card.shows, card=self._replies.in_words(card), to_change=to_change)

    def made_by(self, message: int) -> OldCard | None:
        """If this message of their bot chat is a card: what made it, and when."""
        chat = self._cards.chat_of(message)
        card = None if chat is None else self._chats.state(chat).card
        return OldCard(chat=chat, run=card.run, as_of=card.as_of) if card and chat is not None else None

    def there(self) -> dict[int, tuple[str, str]]:
        """The cards that the owner has now, by their chat: something that changes with the card, and a sentence."""
        found = {}
        for chat in self._chats.all():
            card = self._chats.state(chat).card
            if card and card.message not in (None, REFUSED):
                is_void = card.version != self._chats.version(chat) and card.shows is not Shows.NOT_SURE
                text = IS_VOID if is_void else IS_THERE
                found[chat] = f"{card.message} {is_void}", text.format(chat=chat, shows=IN_WORDS[card.shows])
        return found
