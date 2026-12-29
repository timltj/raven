"""The list of the people, in a file on the host. The owner deletes the lines of those who stay out.

The export doesn't say whom they excluded from the bot, so only they can. The names in it are first names, so each line
also says how many messages there are and when the last one came.
"""

import re
import shutil
from collections.abc import Iterable
from pathlib import Path

from raven.core.clock import local
from raven.core.redaction import redact
from raven.core.storage import write_whole
from raven_import.candidates import Person
from raven_import.errors import RefusedError

FOLDER = "raven-import"  # The import makes this folder and deletes it, also with a copy that an editor made in it.
FILE = "people.txt"
NOT_CHECKED = "NOT CHECKED YET: delete this line when you are done."
HEAD = [
    "# The chats with these people come in. Delete the line of everyone who stays out, and save the file.",
    "# Change nothing else in a line.",
]
LINE = re.compile(r".* \[(\d+)\]", re.ASCII)

IS_THERE = f"There is a list already. Go on with it, or delete the folder {FOLDER} first."
NO_LIST = "There is no list yet. Make it with the step list."
UNCHECKED = "The list still has the line that says that you haven't checked it. Nothing came in."
NOT_CLEAR = (
    "{count} lines of the list are not as I wrote them. Nothing came in. Delete the folder raven-import, and make a new "
    "list."
)
NOBODY = "There is nobody on the list."


def write_list(host: Path, people: Iterable[Person]) -> None:
    folder = host / FOLDER
    if folder.exists():
        raise RefusedError(IS_THERE)
    lines = sorted((_line(each) for each in people), key=str.casefold)
    write_whole(folder / FILE, "".join(f"{line}\n" for line in [*HEAD, NOT_CHECKED, *lines]))


def _line(person: Person) -> str:
    # A name can have signs that turn the rest of the line around, or that end it.
    name = "".join(sign for sign in redact(person.first_name) if sign.isprintable()).strip() or "(no name)"
    last = local(person.messages[-1].at)
    return f"{name}: {len(person.messages)} messages in 12 months, the last one on {last:%d %b %Y} [{person.id}]"


def read_list(host: Path, people: Iterable[int]) -> set[int]:
    """Whom the owner left on the list. `people` are all who could be on it."""
    try:
        lines = (host / FOLDER / FILE).read_text(encoding="utf-8").splitlines()
    except FileNotFoundError:
        raise RefusedError(NO_LIST) from None
    except ValueError:  # An editor saved it as something else.
        raise RefusedError(NOT_CLEAR.format(count="Some")) from None
    if NOT_CHECKED in (line.strip() for line in lines):
        raise RefusedError(UNCHECKED)
    known = set(people)
    found = [LINE.fullmatch(line.strip()) for line in lines if line.strip() and line not in HEAD]
    numbers = {int(each[1]) for each in found if each}
    if wrong := sum(each is None for each in found) + len(numbers - known):
        raise RefusedError(NOT_CLEAR.format(count=wrong))
    if not numbers:
        raise RefusedError(NOBODY)
    return numbers


def delete_list(host: Path) -> None:
    shutil.rmtree(host / FOLDER, ignore_errors=True)
