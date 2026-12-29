"""Who can come in from an export, and if its numbers can be the ones that the bot will get."""

from collections import Counter
from dataclasses import dataclass
from datetime import timedelta

from raven.chats.state import Message
from raven.core.clock import local
from raven.message_handler import TELEGRAM_SERVICE
from raven_import.errors import RefusedError
from raven_import.export import Attachment, Dialog, Export

SAME_NUMBER = (
    "Messages in different chats of the export have the same number, so they are not the numbers that Telegram gives a "
    "bot. Nothing can come in."
)
SAME_ID = "Two chats in the export have the same id, so I can't tell whose they are."


@dataclass(frozen=True)
class Person:
    """Someone who can come in."""

    id: int
    first_name: str
    surnames: str
    messages: list[Message]  # Of the last 12 months, and still with private details.
    attachments: dict[int, Attachment]  # Of all of their messages.


@dataclass(frozen=True)
class Candidates:
    people: dict[int, Person]
    without_id: int  # So many could come in, but nobody knows who they are.


def find_candidates(export: Export) -> Candidates:
    _check_numbers(export)
    since = _a_year_before(export.end)
    recent = [each for each in export.dialogs if max(message.at for message in each.messages) >= since]
    known = [each for each in recent if each.id not in (0, TELEGRAM_SERVICE)]
    if len({each.id for each in known}) < len(known):
        raise RefusedError(SAME_ID)
    return Candidates(
        people={each.id: _person(each, since) for each in known},
        without_id=sum(not each.id for each in recent),
    )


def _check_numbers(export: Export) -> None:
    """An account has one row of numbers for all of its private chats, and a bot that is connected to it gets the same
    ones. So two messages with one number show that these are others."""
    numbers = Counter(message.id for dialog in export.dialogs for message in dialog.messages)
    if numbers and max(numbers.values()) > 1:
        raise RefusedError(SAME_NUMBER)


def _person(dialog: Dialog, since: int) -> Person:
    first, surnames = names(dialog.full_name)
    messages = [each for each in dialog.messages if each.at >= since]
    return Person(dialog.id, first, surnames, messages, dialog.attachments)


def names(full_name: str) -> tuple[str, str]:
    """The first name and the surnames. The export doesn't say where the first one ends, so every later word counts as a
    surname. That removes too much rather than too little."""
    words = full_name.split()
    first = next((word for word in words if any(letter.isalpha() for letter in word)), "")
    return first, " ".join(words[words.index(first) + 1 :]) if first else ""


def _a_year_before(at: int) -> int:
    """The start of the same day a year before."""
    day = local(at).replace(hour=0, minute=0, second=0)
    if (day.month, day.day) == (2, 29):
        day -= timedelta(days=1)
    return int(day.replace(year=day.year - 1).timestamp())
