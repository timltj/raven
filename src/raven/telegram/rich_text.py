"""A text with a look: some of its parts are bold, in italics, quoted and so on. Every message of the bot is one.

Telegram gets the text and the place of each part. Nothing here or there reads markup, so a name, a message or a memory
with a `*` or a `<b>` in it is shown letter for letter, and changes no look.
"""

from collections.abc import Iterable
from dataclasses import dataclass, replace
from typing import Any

Json = dict[str, Any]


def units(text: str) -> int:
    """How long Telegram counts a text. An emoji can be two units or more."""
    return len(text.encode("utf-16-le")) // 2


@dataclass(frozen=True)
class _Part:
    start: int
    end: int
    look: Json  # An entity of Telegram, without its place: https://core.telegram.org/bots/api#messageentity


@dataclass(frozen=True)
class RichText:
    """Make one with the functions below, and put them together with `+`, `lines` and `paragraphs`."""

    text: str = ""
    parts: tuple[_Part, ...] = ()

    def __add__(self, other: str | RichText) -> RichText:
        other, start = plain(other), len(self.text)
        moved = (replace(each, start=each.start + start, end=each.end + start) for each in other.parts)
        return RichText(self.text + other.text, (*self.parts, *moved))

    def __radd__(self, before: str) -> RichText:
        return plain(before) + self

    def __bool__(self) -> bool:
        return bool(self.text)

    def cut(self, start: int, end: int) -> RichText:
        """A piece of it. What is left of a part keeps its look."""
        start, end = min(start, len(self.text)), min(end, len(self.text))
        left = (
            _Part(max(each.start, start) - start, min(each.end, end) - start, each.look)
            for each in self.parts
            if each.start < end and each.end > start
        )
        return RichText(self.text[start:end], tuple(left))

    def strip(self, signs: str) -> RichText:
        """Without these signs at its start and its end."""
        start = len(self.text) - len(self.text.lstrip(signs))
        return self.cut(start, max(start, len(self.text.rstrip(signs))))

    @property
    def units(self) -> int:
        return units(self.text)

    @property
    def entities(self) -> list[Json]:
        """The parts, as Telegram takes them."""
        return [
            {
                **each.look,
                "offset": units(self.text[: each.start]),
                "length": units(self.text[each.start : each.end]),
            }
            for each in self.parts
        ]


def plain(text: str | RichText) -> RichText:
    return RichText(text) if isinstance(text, str) else text


def title(text: str | RichText) -> RichText:
    """What the message is about, on its first line."""
    return bold(text)


def bold(text: str | RichText) -> RichText:
    return _with(text, {"type": "bold"})


def italic(text: str | RichText) -> RichText:
    return _with(text, {"type": "italic"})


def quote(text: str) -> RichText:
    """Words that stand for themselves. On a card, these are the new messages of the person, and below the title of the
    draft only what goes out."""
    return _with(text, {"type": "blockquote"})


def folded(text: str) -> RichText:
    """What only some want to read: Telegram shows its start, and a tap opens all of it."""
    return _with(text, {"type": "expandable_blockquote"})


def struck(text: str | RichText) -> RichText:
    return _with(text, {"type": "strikethrough"})


def code(text: str) -> RichText:
    """A word to type as it is, such as a command, in the middle of a line."""
    return _with(text, {"type": "code"})


def block(text: str, language: str = "") -> RichText:
    """Code, or a text to copy: one tap copies all of it. Nothing else can be in it, not even a link."""
    return _with(text, {"type": "pre", **({"language": language} if language else {})})


def mention(name: str, user: int) -> RichText:
    """A name that opens the person's account. Telegram shows it as plain text if they forbid that."""
    return _with(name, {"type": "text_mention", "user": {"id": user, "is_bot": False, "first_name": name}})


def lines(*parts: str | RichText | None) -> RichText:
    """Each part on a line of its own. What is empty is left out."""
    return _joined(parts, "\n")


def paragraphs(*parts: str | RichText | None) -> RichText:
    """An empty line between the parts. What is empty is left out."""
    return _joined(parts, "\n\n")


def _with(text: str | RichText, look: Json) -> RichText:
    inner = plain(text)
    return RichText(inner.text, (_Part(0, len(inner.text), look), *inner.parts)) if inner else inner


def _joined(parts: Iterable[str | RichText | None], between: str) -> RichText:
    whole = RichText()
    for part in filter(None, parts):
        whole = whole + between + part if whole else plain(part)
    return whole
