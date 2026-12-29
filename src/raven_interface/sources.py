"""Which messages a text of the memory comes from. Each line names them, so that Raven finds what must go when one of them is
edited or deleted: "Has a cat called Biscuit (the person wrote it, 24 Dec 2026, 5012, 5015)".
"""

import re
from collections.abc import Collection, Iterator

# A year or the number of a chat looks like the number of a message, so what surely is one goes first.
NOT_A_MESSAGE = re.compile(
    r"\b(?:\d{1,2} )?(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]* \d{4}\b"
    r"|\b\d{4}-\d\d-\d\d\b"
    r"|-\d+(?=\.md\b|\])"  # The name of a file.
)
NUMBERS = re.compile(r"(\d+)(?:\s*[-–]\s*(\d+))?")


def names(text: str, numbers: Collection[int]) -> bool:
    """If it names one of these messages, also within "5012-5015". In doubt, it does."""
    found = [(int(first), int(last or first)) for first, last in NUMBERS.findall(NOT_A_MESSAGE.sub(" ", text))]
    return any(first <= each <= last or each in (first, last) for first, last in found for each in numbers)


def without(text: str, numbers: Collection[int]) -> str:
    """The text without each entry that names one of them."""
    return "".join(entry for entry in _entries(text) if not names(entry, numbers))


def _entries(text: str) -> Iterator[str]:
    """A line, and those below it that go on with it: they are indented, or have only the source."""
    entry = ""
    for line in text.splitlines(keepends=True):
        if entry and not (line[0] in " \t(" and line.strip()):
            yield entry
            entry = ""
        entry += line
    if entry:
        yield entry
