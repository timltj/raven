"""How the card of a draft looks. Each quoted part is one message, letter for letter as `send.py` sends it."""

from dataclasses import dataclass
from functools import partial
from urllib.parse import quote as in_url

from raven.cards.new_messages import MOST, with_new
from raven.cards.send_permission import BECAUSE
from raven.chats.state import Card, ChatState, Message
from raven.core.events import Button
from raven.telegram.bot_chat import COPY, MAX_LINK, Buttons
from raven.telegram.links import break_links
from raven.telegram.rich_text import RichText, bold, lines, mention, paragraphs, plain, quote, title, units

MAX_COPY = 256  # https://core.telegram.org/bots/api#copytextbutton
FIRST_WORDS = 60  # Characters of the message that a part replies to.
FEWEST_WORDS = 12  # If the card has no room for more. See `REPLY_ROOM` in `proposal.py`.
# What the buttons do, on the first draft of a new owner.
SEND_DOES = "the draft above goes out, exactly as it is."
COPY_DOES = "you can still change it before you send it yourself."
CHANGE_DOES = 'I write a new draft. You can also just reply to this message, such as "shorter".'
DISMISS_DOES = "the card goes away, and nothing is sent."
SERIOUS = bold("This is serious.") + " Review it before you send it."
REACT = "React with {emoji} to {words}. I can't do that for you, so add it in the chat yourself."
LOOK_FIRST = "Look at the chat first: I can't tell if my last message arrived there."


@dataclass(frozen=True)
class Look:
    """What a message of the bot chat shows."""

    text: RichText
    buttons: Buttons = ()


def draft_card(chat: int, name: str, state: ChatState, card: Card, messages: list[Message]) -> Look:
    """The card as it is now. `messages` are the ones of the chat."""
    link = _link(state, card)
    who = name if link else mention(name, chat)  # Without the link, only the name on the card can open the chat.
    sticker = "Then the sticker above." if card.bubbles else "The sticker above."
    send = [] if card.blocked else [("Send", f"{Button.SEND}:{chat}")]
    copy = [("Copy to chat", link) if link else ("Copy text", _copy(chat, card))] if card.bubbles else []
    change = [("Say what to change", f"{Button.CHANGE}:{chat}")]
    does = [(send, SEND_DOES), (copy, COPY_DOES), (change, CHANGE_DOES), (dismiss(chat), DISMISS_DOES)]
    explained = lines(*(bold(label) + f": {what}" for button, what in does for label, _ in button))

    def text(longest: int, explains: bool) -> RichText:
        first_words = partial(_first_words, messages, longest=longest)
        return paragraphs(
            title("Draft for " + plain(who)),
            SERIOUS if card.serious else None,
            card.note,
            LOOK_FIRST if state.maybe_sent else None,
            *(
                lines(
                    f"↩ to {first_words(number)}" if number else None, quote(part) if isinstance(part, str) else sticker
                )
                for part, number in card.parts
            ),
            reaction_line(card, messages, longest),
            BECAUSE[card.blocked] if card.blocked else None,
            explained if explains else None,
        )

    sizes = ((FIRST_WORDS, card.explains), (FIRST_WORDS, False), (FEWEST_WORDS, False))
    fits = next((found for size in sizes if (found := text(*size)).units <= MOST), text(*sizes[-1]))
    return Look(
        with_new(name, card, messages, fits), [row for row in ([*send, *copy], [*change, *dismiss(chat)]) if row]
    )


def dismiss(chat: int) -> list[tuple[str, str]]:
    """The button that each card has."""
    return [("Dismiss", f"{Button.DISMISS}:{chat}")]


def reaction_line(card: Card, messages: list[Message], longest: int = FIRST_WORDS) -> str:
    """The reaction that the card suggests, if there is one."""
    if not card.reaction:
        return ""
    return REACT.format(emoji=card.reaction, words=_first_words(messages, card.react_to, longest))


def all_text(card: Card) -> str:
    return "\n\n".join(card.bubbles)


def _first_words(messages: list[Message], number: int, longest: int) -> str:
    """The start of a message in quotes. The links in it are broken last, because a cut can make a new one."""
    if (text := next((each.text for each in messages if each.id == number), None)) is None:
        return "an older message"  # So many came after it that it isn't stored any more.
    text = " ".join(text.split())
    return f'"{break_links(text if len(text) <= longest else f"{text[: longest - 1]}…")}"'


def _link(state: ChatState, card: Card) -> str:
    """It opens the chat with the draft in the message box. Empty if there is none: Telegram has such a link only for a
    username."""
    link = f"tg://resolve?domain={state.username}&text={in_url(all_text(card), safe='')}"
    return link if state.username and len(link) <= MAX_LINK else ""


def _copy(chat: int, card: Card) -> str:
    """The data of a button that only copies: by itself, or through a message to copy from."""
    text = all_text(card)
    return f"{COPY}{text}" if units(text) <= MAX_COPY else f"{Button.COPY}:{chat}"
