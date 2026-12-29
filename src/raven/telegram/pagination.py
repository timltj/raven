"""A text or a list that can be too long for one message, and the buttons to go through its pages and back to the help."""

from collections.abc import Sequence

from raven.core.events import Button
from raven.telegram.rich_text import RichText, units

ROOM = 3900  # Telegram takes 4096.
MOST = 8  # Entries of a list on a page, so that it fits on the screen of a phone.
TO_HELP = [("‹ Help", Button.HELP.value)]  # The last row of each list.


def pages(text: RichText) -> list[RichText]:
    """Cut a text into parts that fit in one message each, at the end of a line if possible. Nothing is left out."""
    found, start, at = list[RichText](), 0, 0
    for line in text.text.split("\n"):
        for piece in range(at, at + (len(line) or 1), ROOM // 2):
            end = min(piece + ROOM // 2, at + len(line))
            if units(text.text[start:end]) > ROOM:
                found.append(text.cut(start, piece))
                start = piece
        at += len(line) + 1
    return [page.strip("\n") for page in (*found, text.cut(start, at)) if page.text.strip()]


def one_page[T](entries: Sequence[T], page: int) -> tuple[Sequence[T], int, int]:
    """The entries on this page of a list, the number of the page, and how many pages there are. If the list has become
    shorter, it is the last page."""
    count = max(1, -(-len(entries) // MOST))
    page = min(max(page, 0), count - 1)
    return entries[page * MOST : (page + 1) * MOST], page, count


def arrows(page: int, count: int, data: str) -> list[list[tuple[str, str]]]:
    """The row below a page: back, where the owner is, and next. `data` is the button without the number of a page."""
    if count < 2:
        return []
    row = [(f"{page + 1}/{count}", Button.HERE.value)]
    if page > 0:
        row.insert(0, ("‹ Back", f"{data}:{page - 1}"))
    if page + 1 < count:
        row.append(("Next ›", f"{data}:{page + 1}"))
    return [row]
