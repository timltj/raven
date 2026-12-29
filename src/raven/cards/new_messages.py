"""What the person wrote since the owner's last message, as each card shows it above everything else.

It isn't called "unread": Telegram tells no bot what the owner has read. The words are a stranger's, so all of them are in
one quote below a title of the app, and nothing in them can look like a part of the card. A link in them opens what that
person wrote and nothing else, so one in a text that is cut can't open.
"""

from collections.abc import Sequence

from raven.chats.state import Card, Message
from raven.core.events import By
from raven.telegram.links import break_links
from raven.telegram.rich_text import RichText, folded, lines, paragraphs, plain, quote, title, units

MOST = 4096  # Telegram takes no longer message.
MOST_LINES = 5  # More of them are folded, so that the draft stays in sight.
WIDTH = 40  # So many signs are about one line on a phone.
LEAST = 40  # A start of a message that is shorter than this says nothing.


def last_of_owner(messages: Sequence[Message]) -> int:
    """The number of the owner's last message, or 0. All that has a higher one is new."""
    return max((each.id for each in messages if each.by is By.OWNER), default=0)


def with_new(name: str, card: Card, messages: Sequence[Message], text: RichText) -> RichText:
    """The whole card: the new messages of the chat, and then `text`, which always has its room."""
    since = last_of_owner(messages) if card.since is None else card.since
    new = [each.text for each in messages if each.by is By.PERSON and each.id > since]
    return paragraphs(_section(name, new, MOST - text.units - units("\n\n")), text)


def _section(name: str, texts: list[str], room: int) -> RichText:
    if not texts:
        return RichText()
    head, found = title("New from " + name), RichText()
    if (whole := lines(head, _quoted(texts))).units <= room:
        return whole
    for left_out in range(len(texts) - 1, 0, -1):  # The newest ones matter most.
        more = lines(head, _left_out(left_out), _quoted(texts[left_out:]))
        if more.units > room:
            break
        found = more
    if found:
        return found
    head = lines(head, _left_out(len(texts) - 1) if len(texts) > 1 else None)
    if (left := room - head.units - 1) >= LEAST:
        return lines(head, _quoted([_start_of(texts[-1], left)]))
    nothing = plain(f"New messages that don't fit here: {len(texts)}.")
    return nothing if nothing.units <= room else RichText()


def _left_out(count: int) -> str:
    return "1 earlier message doesn't fit here." if count == 1 else f"{count} earlier messages don't fit here."


def _quoted(texts: list[str]) -> RichText:
    text = "\n".join(texts)
    count = sum(max(1, -(-units(line) // WIDTH)) for line in text.split("\n"))
    return folded(text) if count > MOST_LINES else quote(text)


def _start_of(text: str, room: int) -> str:
    """The links in it are broken last, because a cut can make a new one."""
    text = text[:room]
    while units(short := f"{break_links(text)}…") > room:
        text = text[: len(text) * 9 // 10]
    return short
