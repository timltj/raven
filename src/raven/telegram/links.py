"""Links in a text from Claude. Telegram makes a link of each address, and one tap opens it.

A prompt injection in a chat can make Claude put something private into a link. So one that nobody else wrote is broken.
"""

import re
from collections.abc import Callable
from typing import Any
from urllib.parse import urlsplit

from raven.core.redaction import PHONE
from raven.telegram.top_level_domains import ENDINGS

# A part of a name between two dots, and what can stand before an "@", as Telegram reads them:
# https://github.com/tdlib/td/blob/master/td/telegram/MessageEntity.cpp (`match_urls` and `fix_url`, read 27 Dec 2026)
PART = r"[\w~\u00c0-\u1fff\u200c\u200d\u2010-\u2015\u2070-\U0010ffff-]+"
USER = r"(?:[^\s/\[\]{}()'`<>\"@«»]+@)?"
# What can be a link: an address with its kind, a name with dots, or four numbers.
LINK = re.compile(
    rf"[a-z][a-z0-9+.-]*://\S+|{USER}(?:(?:{PART}\.)+(?P<ending>[^\W\d_]{{2,}}\b|[^\x00-\x7f]{{2,}})"
    r"|(?<![\w.-])(?:\d{1,3}\.){3}\d{1,3}(?![\w-]))(?P<path>[:/?#]\S*)?",
    re.IGNORECASE,
)
KIND = re.compile(r"[a-z][a-z0-9+.-]*://", re.IGNORECASE)
SITE = re.compile(rf"^(?:{KIND.pattern})?[^/?#@]*(?=[/?#]|$)", re.IGNORECASE)
AFTER_LINK = ".,;:!?)]}>'\""


def break_links(text: str, may_stay: Callable[[str], bool] = lambda link: False) -> str:
    """Put spaces into each link, so that nobody can open it, except those that may stay.

    A name with dots and another ending, such as "ok.lah", is no link for Telegram, so it stays as it is."""

    def check(found: re.Match[str]) -> str:
        ending, path = found["ending"], found["path"] or ""
        if ending and ending.isascii() and ending.lower() not in ENDINGS:
            return found[0].removesuffix(path) + break_links(path, may_stay)
        link = found[0].rstrip(AFTER_LINK)
        return found[0] if may_stay(link) else with_spaces(link) + found[0][len(link) :]

    return LINK.sub(check, text)


def links_in(text: str) -> list[str]:
    return [each[0].rstrip(AFTER_LINK) for each in LINK.finditer(text)]


def around_addresses(text: str, change: Callable[[str], str]) -> str:
    """Change a text of the owner, but no address of a page in it: without a part of it, the page can't open."""
    parts, end = list[str](), 0
    for match in LINK.finditer(text):
        if _is_page(match):
            parts += [change(text[end : match.start()]), match[0]]
            end = match.end()
    return "".join([*parts, change(text[end:])])


def _is_page(match: re.Match[str]) -> bool:
    """If a match of `LINK` is the address of a page. Not for a phone number beside a word, such as "9123 4567.is it right"."""
    if kind := KIND.match(match[0]):
        return kind[0].lower() in ("https://", "http://")
    # A name alone can also be a surname before the next sentence, such as "i met surname.is he ok".
    if not match["path"] or not _can_open(match):
        return False
    name_ends = match.start() + len(re.split("[/?#]", match[0], maxsplit=1)[0])
    return not any(phone.start() < name_ends and phone.end() > match.start() for phone in PHONE.finditer(match.string))


def _can_open(match: re.Match[str]) -> bool:
    ending = match["ending"]
    if "@" in match[0].partition("/")[0] or (ending and ending.isascii() and ending.lower() not in ENDINGS):
        return False  # An email address, or no link for Telegram.
    try:
        return bool(urlsplit(f"https://{match[0].rstrip(AFTER_LINK)}").netloc)
    except ValueError:
        return False


def with_spaces(link: str) -> str:
    return link.replace("://", ":// ").replace(".", ". ")


def _with_small_site(link: str) -> str:
    """As a browser opens it: a capital means nothing in the name of the site, and something in all that follows."""
    return SITE.sub(lambda found: found[0].lower(), link)


class Links:
    """Breaks the links in an answer of Claude, except those that are in a text that Claude didn't write."""

    def __init__(self, known: Callable[[], str]) -> None:
        """`known` gives all that others wrote, one text on each line. It is only asked if there is a link."""
        self._known = known
        self._text: str | None = None
        self.broken = 0

    def check[T](self, answer: T) -> T:
        """The same answer, with every new link in any of its texts broken."""
        checked: Any = answer
        if isinstance(answer, str):
            checked = break_links(answer, self._may_stay)
        elif isinstance(answer, list):
            checked = [self.check(each) for each in answer]
        elif isinstance(answer, dict):
            checked = {key: self.check(each) for key, each in answer.items()}
        return checked  # type: ignore[no-any-return]

    def _may_stay(self, link: str) -> bool:
        if self._text is None:
            self._text = self._known()
        stays = link in self._text or _with_small_site(link) in self._text
        self.broken += not stays
        return stays
