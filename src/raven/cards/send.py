"""Send: the only module that can write to a person, and only after the owner's tap.

A tap gives an approval for exactly the messages on that card, in that chat. Before each one goes out, its number is on the
disk (`Card.tried`). So after a stop, or after an answer that nobody understands, it never goes out again: the card
becomes one that tells the owner to look at the chat.
"""

from typing import Any

from raven.cards.cards import Cards
from raven.cards.outcomes import Became, Outcomes, parts_of
from raven.cards.replies import Replies
from raven.cards.send_permission import BECAUSE, SendPermission
from raven.chats.state import Card, Message, Sticker
from raven.chats.store import ChatStore
from raven.core import events as E
from raven.core.app_state import AppState
from raven.core.events import By, NoSend, Shows, Unsure
from raven.core.log import Log
from raven.telegram.api import (
    Call,
    Gateway,
    TelegramError,
    TelegramNotReachedError,
    TelegramRejectedError,
)
from raven.telegram.bot_chat import NO_PREVIEW

SENT = "Sent."
NO_REPLY = "Sent, but not as a reply. The message that it answers is gone."
NOT_ALL_REPLIES = "Sent, but not every reply hangs on its message, because that one is gone."
NOT_SENT = (400, 401, 403, 404, 429)  # Telegram's numbers for a clear no. With any other, a message may have arrived.
TOO_MANY = 429
REFUSED = "Telegram refused it, so nothing went out. Copy the draft and send it yourself."
PAUSE = "Telegram wants a pause, so nothing went out. Tap Send again in a minute."
NOT_REACHED = "I can't reach Telegram, so nothing went out. Tap Send again later."
PARTLY = "Only {count} of {all} messages went out."
REACT = " Now add the {emoji} yourself."
UNCLEAR = "I can't tell if it arrived. Look at the chat."


class Send:
    def __init__(
        self,
        gateway: Gateway,
        app: AppState,
        chats: ChatStore,
        cards: Cards,
        replies: Replies,
        can_send: SendPermission,
        outcomes: Outcomes,
        log: Log,
    ) -> None:
        self._outcomes = outcomes
        self._gateway = gateway
        self._app = app
        self._chats = chats
        self._cards = cards
        self._replies = replies
        self._can_send = can_send
        self._log = log

    def on_send(self, values: list[str], message: int) -> str:
        """The owner tapped Send on this message of their bot chat."""
        chat = int(values[0])
        if why := self._why_not(chat, message):
            self._log.event(E.SEND_REFUSED, chat=chat, why=why)
            return BECAUSE[why]
        card, connection = self._chats.state(chat).card, self._app.now.connection
        assert card and connection  # `_why_not` looked.
        log = self._log.in_run(chat, card.run)
        to = {"business_connection_id": connection.id, "chat_id": chat}
        calls = _calls(to, card)
        read: list[Call] = []
        done = SENT
        if connection.can_read:  # Up to what they knew when they tapped. A newer message stays unread.
            newest = max(each.id for each in self._chats.messages(chat) if each.by is By.PERSON)
            read = [("readBusinessMessage", {**to, "message_id": newest})]
        with self._gateway.approval(chat, [*calls, *read]):
            for number, (method, params) in enumerate(calls, 1):
                self._chats.change(chat, card=card.model_copy(update={"tried": number}))
                try:
                    sent = self._gateway.call(method, **params)
                except (TelegramNotReachedError, TelegramRejectedError) as error:
                    code = error.code if isinstance(error, TelegramRejectedError) else 0
                    if code and code not in NOT_SENT:
                        return self._not_sure(chat, Unsure.NO_ANSWER)
                    log.event(E.SEND_REJECTED, part=number, parts=len(calls), code=code)
                    return self._offer_the_rest(chat, card, number, len(calls), code)
                except TelegramError:
                    return self._not_sure(chat, Unsure.NO_ANSWER)
                self._keep(chat, card, number, sent)
                if "reply_parameters" in params and "reply_to_message" not in sent:
                    # Telegram does so by itself, and there is no way to forbid it.
                    done = NO_REPLY if len(calls) == 1 else NOT_ALL_REPLIES
                log.event(E.PART_SENT, part=number, parts=len(calls))
            self._replies.sent(chat)
            log.event(E.DRAFT_SENT, parts=len(calls))
            self._mark_as_read(read, log)
        return done + (REACT.format(emoji=card.reaction) if card.reaction else "")

    def _mark_as_read(self, calls: list[Call], log: Log) -> None:
        try:
            for method, params in calls:
                self._gateway.call(method, **params)
                log.event(E.CHAT_READ)
        except TelegramError as error:
            log.event(E.READ_FAILED, error=error)

    def recover(self) -> None:
        """Call it before anything else in a step. A send is over within its step, so a card that is still on its way
        now was interrupted, by a stop or by a full disk."""
        for chat in self._chats.all():
            if (card := self._chats.state(chat).card) and card.tried:
                self._not_sure(chat, Unsure.STOPPED)

    def _not_sure(self, chat: int, why: Unsure) -> str:
        """Nobody knows if the message that was tried last arrived. The ones before it did, and the ones after it never
        went out. The owner gets the words of both to compare with the chat, and no Send."""
        state = self._chats.state(chat)
        card = state.card
        assert card and card.tried
        parts = parts_of(card)
        maybe, rest = parts[card.tried - 1], "\n\n".join(parts[card.tried :])
        text = f"I can't tell if this arrived:\n\n{maybe}"
        if rest:
            text += f"\n\nThis didn't go out:\n\n{rest}"
        note = Card(
            shows=Shows.NOT_SURE,
            version=self._chats.version(chat),
            run=card.run,
            for_owner=text,
            urgent=card.urgent,
            as_of=card.as_of,
            since=card.since,
        )
        self._chats.change(
            chat,
            card=self._cards.after(card, note),
            maybe_sent=[*state.maybe_sent, self._chats.redact(chat, maybe)],
        )
        self._log.in_run(chat, card.run).event(E.SEND_UNCLEAR, part=card.tried, parts=len(parts), why=why)
        self._outcomes.tell(chat, card, Became.SENT_UNCLEAR)
        return UNCLEAR

    def _offer_the_rest(self, chat: int, card: Card, number: int, count: int, code: int) -> str:
        """This message didn't go out, and that is sure. So the owner can send it, and the ones after it, with a new
        tap."""
        if number == 1:
            self._chats.change(chat, card=card)
            return PAUSE if code == TOO_MANY else REFUSED if code else NOT_REACHED
        partly = PARTLY.format(count=number - 1, all=count)
        rest = Card(
            shows=Shows.DRAFT,
            version=self._chats.version(chat),  # The chat has what went out just now, and nothing else is new.
            run=card.run,
            bubbles=card.bubbles[number - 1 :],
            reply_to=card.reply_to[number - 1 :],
            sticker=card.sticker,
            reaction=card.reaction,
            react_to=card.react_to,
            note=f"{partly} This is the rest.",
            urgent=card.urgent,
            serious=card.serious,
            as_of=card.as_of,
            since=card.since,  # What went out just now is no answer to all of it.
        )
        self._chats.change(chat, card=self._cards.after(self._chats.state(chat).card, rest))
        self._outcomes.tell(chat, card, Became.SENT_PARTLY)  # The first one counts, whatever becomes of the rest.
        return partly

    def _why_not(self, chat: int, message: int) -> NoSend | None:
        card = self._chats.state(chat).card if self._chats.exists(chat) else None
        if card is None or card.message != message or card.shows is not Shows.DRAFT or card.tried:
            return NoSend.OLD_CARD
        if card.version != self._chats.version(chat):
            return NoSend.CHAT_CHANGED
        return self._can_send.why_not(chat)

    def _keep(self, chat: int, card: Card, number: int, sent: dict[str, Any]) -> None:
        """Put a sent message in the history. If Telegram reports it too, its number is known already."""
        text = self._chats.redact(chat, parts_of(card)[number - 1])
        self._chats.put(
            chat, Message(id=sent["message_id"], at=sent["date"], by=By.OWNER, text=text, not_their_words=True)
        )


def _calls(to: dict[str, Any], card: Card) -> list[Call]:
    """Each message of the draft as a call. The card shows no preview of a link, so the message has none."""
    calls = list[Call]()
    for part, number in card.parts:
        reply = {"reply_parameters": {"message_id": number}} if number else {}
        if isinstance(part, Sticker):
            calls.append(("sendSticker", {**to, "sticker": part.id, **reply}))
        else:
            calls.append(("sendMessage", {**to, "text": part, "link_preview_options": NO_PREVIEW, **reply}))
    return calls
