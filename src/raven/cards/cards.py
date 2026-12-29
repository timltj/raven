"""The one card of each chat that waits for the owner: the draft, a question to them, or why there is no draft.

A card is first in the state of its chat, and `show_waiting` then brings it to the owner. So a stop loses none. The new
one comes first, and then the one before goes, with all that belongs to it.
"""

from raven.cards.card_text import LOOK_FIRST, Look, all_text, dismiss, draft_card, reaction_line
from raven.cards.new_messages import with_new
from raven.cards.outcomes import Became, Outcomes
from raven.cards.send_permission import SendPermission
from raven.chats.state import Card
from raven.chats.store import ChatStore
from raven.core import events as E
from raven.core.app_state import AppState
from raven.core.events import Shows
from raven.core.log import Log
from raven.telegram.bot_chat import REFUSED, BotChat
from raven.telegram.rich_text import block, lines, paragraphs, title

NO_STICKER = "Claude chose a sticker that I can't show, so it isn't in this draft."
OLD_CARD = "This card is old."
TITLES = {
    Shows.QUESTION: "Question about {name}",
    Shows.NO_DRAFT: "No draft for {name}",
    Shows.REACTION: "Reaction for {name}",
    Shows.NOT_SURE: "Look at {name}'s chat before you write",
}
HOW_TO_ANSWER = {
    Shows.QUESTION: "Reply to this message with the answer.",
    Shows.REACTION: "Want to write something instead? Reply here and tell me what it should say.",
}


class Cards:
    def __init__(
        self, app: AppState, chats: ChatStore, can_send: SendPermission, bot_chat: BotChat, outcomes: Outcomes, log: Log
    ) -> None:
        self._app = app
        self._outcomes = outcomes
        self._chats = chats
        self._can_send = can_send
        self._bot_chat = bot_chat
        self._log = log

    def after(self, before: Card | None, new: Card) -> Card:
        """The new card for the state of a chat, in place of the one there. All messages of that one go once it is shown."""
        return new.model_copy(update={"beside": [], "replaces": before.messages if before else []})

    def clear(self, chat: int, became: Became) -> None:
        """Nothing waits for the owner in this chat any more. `became`: what that means for a draft."""
        if (card := self._chats.state(chat).card) is None:
            return
        self._bot_chat.discard(card.messages)
        self._chats.change(chat, card=None)
        self._log.event(E.CARD_REMOVED, chat=chat)
        self._outcomes.tell(chat, card, became)

    def bring(self, chat: int) -> bool:
        """The owner wants to see the card of this chat now, so it comes again as the newest message. False if there is
        none."""
        if (card := self._chats.state(chat).card) is None:
            return False
        again = self.after(card, card.model_copy(update={"message": None, "sound": False}))
        self._chats.change(chat, card=again.model_copy(update={"sticker_shown": False}))
        return True

    def show_waiting(self) -> None:
        for chat in self._chats.all():
            card = self._chats.state(chat).card
            if card and card.message is None:
                self._show(chat, card)
            elif card and card.shows is Shows.DRAFT and card.blocked != self._can_send.why_not(chat):
                self._show_if_it_can_go(chat, card)

    def _show(self, chat: int, card: Card) -> None:
        log = self._log.in_run(chat, card.run)
        if card.shows is Shows.DRAFT:
            card = self._show_sticker(chat, card, log)
            card = self._with_reason(chat, card)
        look = self._look(chat, card)
        message = self._bot_chat.tell(look.text, look.buttons, card.sound)
        if message == REFUSED:
            log.event(E.CARD_REFUSED)
            card = card.model_copy(update={"explains": False})  # Nobody has read it, so another one does it.
        else:
            log.event(E.CARD_SHOWN, shows=card.shows, bubbles=len(card.bubbles), sound=card.sound)
        self._chats.change(chat, card=card.model_copy(update={"message": message, "replaces": []}))
        self._bot_chat.discard(card.replaces)

    def _show_sticker(self, chat: int, card: Card, log: Log) -> Card:
        """The owner sees the sticker itself, right above the card. If they can't, the draft goes on without it."""
        if card.sticker is None or card.sticker_shown:
            return card
        message = self._bot_chat.show_sticker(card.sticker.id)
        new: dict[str, object] = {"sticker_shown": True, "beside": [*card.beside, message]}
        if message == REFUSED:
            log.event(E.STICKER_REFUSED)
            new = {"sticker": None, "bubbles": [card.sticker.emoji]}  # The emoji stands for it.
            if card.bubbles:
                new = {"sticker": None, "note": "\n".join(filter(None, [card.note, NO_STICKER]))}
        card = card.model_copy(update=new)
        self._chats.change(chat, card=card)
        return card

    def _show_if_it_can_go(self, chat: int, card: Card) -> None:
        """A right has changed, or a day has gone by. So the card on the screen gets a Send, or loses it."""
        card = self._with_reason(chat, card)
        look = self._look(chat, card)
        if card.message != REFUSED:  # If it is gone, `/inbox` brings it as it is now.
            self._bot_chat.edit(card.message or 0, look.text, look.buttons)
        self._chats.change(chat, card=card)
        self._log.in_run(chat, card.run).event(E.SEND_CHANGED, can_send=card.blocked is None)

    def _with_reason(self, chat: int, card: Card) -> Card:
        """This draft as it can go now. The first one that has a Send explains its buttons to a new owner."""
        blocked = self._can_send.why_not(chat)
        is_first = blocked is None and self._app.now.welcome is not None and not self.is_explained()
        return card.model_copy(update={"blocked": blocked, "explains": card.explains or is_first})

    def is_explained(self) -> bool:
        """If a draft that explains its buttons is in the bot chat."""
        cards = (self._chats.state(chat).card for chat in self._chats.all())
        return any(card and card.explains and card.message for card in cards)

    def _look(self, chat: int, card: Card) -> Look:
        name, messages = self._chats.name(chat), self._chats.messages(chat)
        if card.shows is Shows.DRAFT:
            return draft_card(chat, name, self._chats.state(chat), card, messages)
        must_look = self._chats.state(chat).maybe_sent and card.shows is not Shows.NOT_SURE
        head = title(TITLES[card.shows].format(name=name))
        whole = paragraphs(
            lines(head, card.for_owner or reaction_line(card, messages)),
            card.note,
            HOW_TO_ANSWER.get(card.shows),
            LOOK_FIRST if must_look else None,
        )
        if card.shows is Shows.NOT_SURE:  # The owner must look at the chat itself, and the card stays if that changes.
            return Look(whole, [dismiss(chat)])
        return Look(with_new(name, card, messages, whole), [dismiss(chat)])

    # --- what the owner does with a card ---

    def chat_of(self, message: int) -> int | None:
        """The chat whose card this message is, or goes with."""
        for chat in self._chats.all():
            card = self._chats.state(chat).card
            if card and message in (card.message, *card.beside):
                return chat
        return None

    def on_change(self, values: list[str], message: int) -> str:
        """The owner tapped "Say what to change". They can also reply to the card itself."""
        chat = int(values[0])
        if self._card_on(message, chat) is None:
            return OLD_CARD
        asked = self._bot_chat.tell(
            lines(title(f"What should I change for {self._chats.name(chat)}?"), "Reply to this message."),
            wants_reply=True,
        )
        self._add_beside(chat, asked)
        if card := self._chats.state(chat).card:
            self._chats.change(chat, card=card.model_copy(update={"asks_change": [*card.asks_change, asked]}))
        return ""

    def asks_change(self, chat: int, message: int) -> bool:
        """If this message is the question "What should I change?"."""
        card = self._chats.state(chat).card
        return card is not None and message in card.asks_change

    def on_dismiss(self, values: list[str], message: int) -> str:
        """The owner wants no card for this chat. The next message of the person can bring a new one."""
        chat = int(values[0])
        if self._card_on(message, chat) is None:
            return OLD_CARD
        self.clear(chat, Became.DISMISSED)
        return ""

    def on_copy(self, values: list[str], message: int) -> str:
        """The owner tapped "Copy text", and the draft is too long for a button that copies by itself."""
        chat = int(values[0])
        if (card := self._card_on(message, chat)) is None:
            return OLD_CARD
        self._add_beside(chat, self._bot_chat.tell(block(all_text(card)), sound=False))
        return "Tap the text to copy it."

    def _card_on(self, message: int, chat: int) -> Card | None:
        """The card of this chat, if it is this message and no other one."""
        card = self._chats.state(chat).card if self._chats.exists(chat) else None
        return card if card and card.message == message else None

    def _add_beside(self, chat: int, message: int) -> None:
        """This message of the bot chat goes when the card goes."""
        if card := self._chats.state(chat).card:
            self._chats.change(chat, card=card.model_copy(update={"beside": [*card.beside, message]}))
