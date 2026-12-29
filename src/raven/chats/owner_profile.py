"""How the owner writes, and the facts about them, as they filled them in before the first start.

Both files are copied from `me/` once, at the first start, and the agent gets them for its memory. After that, what the
owner types changes only the memory of the agent, and a change in `me/` does nothing. Here, they only say which links are
the owner's own.
"""

import re
import shutil
from pathlib import Path

from raven.core import events as E
from raven.core.log import Log
from raven.core.storage import write_whole

NAMES = ("voice.md", "facts.md")
EXAMPLE = Path(__file__).resolve().parents[3] / "examples"  # In the image too.

HOW = "This makes what is missing from the example: mkdir -p me && cp -n examples/*.md me/\nThen write your own in it."


class NoTextsError(Exception):
    """A file in `me/` is missing, empty or still the example, so the app can't start for the first time. The text is
    safe to print."""


def read_me(data: Path, me: Path) -> dict[str, str]:
    """Both files in `me/`, by name, or nothing if they were copied already."""
    if (data / "shared").exists():
        return {}
    texts, wrong = {}, []
    for name in NAMES:
        try:
            texts[name] = (me / name).read_text(encoding="utf-8")
        except OSError, ValueError:
            wrong.append(f"I can't read me/{name}.")
            continue
        if not says_something(texts[name]):
            wrong.append(f"me/{name} is empty.")
        elif _plain(texts[name]) == _plain((EXAMPLE / name).read_text(encoding="utf-8")):
            wrong.append(f"me/{name} is still the example, so Claude would take a made-up person for you.")
    if wrong:
        raise NoTextsError("\n".join([*wrong, HOW]))
    return texts


class OwnerProfile:
    def __init__(self, data: Path, me: Path, log: Log) -> None:
        self.folder = data / "shared"
        if not (texts := read_me(data, me)):
            return
        new = data / ".shared.new"  # Whole or not at all.
        shutil.rmtree(new, ignore_errors=True)
        for name, text in texts.items():
            write_whole(new / name, text)
        new.replace(self.folder)
        log.event(E.VOICE_COPIED)

    def voice(self) -> str:
        """How the owner writes."""
        return _plain(self.texts()["voice.md"])

    def facts(self) -> str:
        """The facts about the owner."""
        return _plain(self.texts()["facts.md"])

    def texts(self) -> dict[str, str]:
        """Both files as they are, with the notes for the owner."""
        return {name: (self.folder / name).read_text(encoding="utf-8") for name in NAMES}


def says_something(text: str) -> bool:
    """If Claude would get anything of this text."""
    return bool(_plain(text))


def _plain(text: str) -> str:
    """Without `<!-- notes -->`, which are for the owner."""
    return re.sub(r"<!--.*?-->", "", text, flags=re.DOTALL).strip()
