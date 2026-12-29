"""The number of the form in which the data is stored, in `data/version`.

Add 1 to `VERSION` with every change after which an older app would misread the data or lose some of it. A new field in
a state file is such a change, because an older app writes the file again without it.
"""

from pathlib import Path

from raven.core.storage import write_whole

VERSION = 9  # With 8, only the agent has the memory. 9 came with `/clear`, and with drafts for serious messages.
FILE = "version"
NOT_WHOLE = "not whole"  # In place of the number, while a restore puts a backup in the place of the data.


class WrongVersionError(Exception):
    """The app can't use this data. The text is safe to print."""


def check_version(text: str | None) -> None:
    """`text` is what is in the file, or None if there is none: then the data is new, or from before it had a number."""
    if text is None:
        return
    try:
        number = int(text)
    except ValueError:
        raise WrongVersionError("The data isn't whole. If a restore stopped before its end, do it again.") from None
    if number > VERSION:
        raise WrongVersionError(
            f"The data is from a newer Raven: it has version {number}, and this code knows only {VERSION}. "
            "Get the newest code first."
        )


def check_data(data: Path) -> None:
    """Raise an error if the app must not start on this folder. It changes nothing."""
    path = data / FILE
    check_version(path.read_text(encoding="utf-8", errors="replace") if path.exists() else None)


def mark_data(data: Path) -> None:
    """From now on, this app writes here."""
    check_data(data)
    write_whole(data / FILE, f"{VERSION}\n")
