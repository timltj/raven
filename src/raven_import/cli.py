"""The command line. Whatever goes wrong, it prints no name, no message and no path. Only `look` shows any, to the
owner.

The name of the export's folder can have the names of people and the password in it. So neither of them is an argument,
because every list of programs shows those. Whatever a step asks for comes on its input, each on a line.
"""

import argparse
import sys
import traceback
from collections.abc import Callable, Sequence
from errno import ENOSPC
from getpass import getpass
from pathlib import Path
from typing import Any, NoReturn

from raven.chats.owner_profile import NoTextsError
from raven.cli import ROOT, SETTINGS, CommandError, say
from raven.core.clock import set_clock
from raven.core.schema_version import WrongVersionError
from raven.settings import Settings, WrongSettingsError, read_settings
from raven_import import steps
from raven_import.errors import RefusedError
from raven_import.look import Screen, look
from raven_import.reading import without_proxy

STEPS: dict[str, tuple[Callable[..., str], tuple[str, ...]]] = {
    "list": (steps.make_list, ("export", "password", "host", "settings")),
    "fill": (steps.fill, ("export", "password", "host", "data", "settings")),
    "two": (steps.read_two, ("data", "me", "sdk", "say", "settings")),
    "rest": (steps.read_rest, ("data", "me", "sdk", "say", "settings")),
    "again": (steps.read_again, ("export", "password", "which", "data", "settings")),
    "look": (look, ("data", "screen")),
    "finish": (steps.finish, ("export", "answer", "host", "data")),
}
PATHS = {  # Where each one is in the container. `./raven` gives a step only those that it needs.
    "host": (Path("/host"), "a folder on the host, where the list comes"),
    "data": (ROOT / "data", "the data folder of Raven"),
    "me": (ROOT / "me", "the folder with how the owner writes and the facts about them"),
}
ASKED: dict[str, tuple[str, Callable[[str], object]]] = {
    "export": ("The folder of the export: ", Path),
    "password": ("Its password: ", str),
    "which": ("The numbers of the chats, or all: ", str),
    "answer": ("Has the owner read the memories, and can the export go? Type yes: ", str),
}
HIDDEN = {"export", "password"}  # Someone who types these doesn't see them.
OURS: dict[str, Callable[[Any], object]] = {  # Each one gets the settings.
    "sdk": without_proxy,
    "say": lambda settings: say,  # For the steps that take long.
    "screen": lambda _: Screen(),
    "settings": lambda settings: settings,
}
DISK_FULL = "The disk is full, or the part of it that Docker may use. Make room, and do the same step again."
WITHOUT_SETTINGS = {"look", "finish"}  # They need no local time and no Claude, so `./raven` gives them no `.env`.


class Parser(argparse.ArgumentParser):
    def error(self, message: str) -> NoReturn:
        """The message quotes what was typed."""
        raise RefusedError(f"I don't understand that. {self.format_usage().strip()}")


def main(args: Sequence[str] | None = None) -> None:
    try:
        print(_run(args))
    except (RefusedError, CommandError, NoTextsError, WrongSettingsError, WrongVersionError) as why:
        sys.exit(str(why))
    except KeyboardInterrupt:
        sys.exit("Stopped. You can do the same step again.")
    except Exception as bug:  # Its text and a normal traceback can quote a chat.
        if isinstance(bug, OSError) and bug.errno == ENOSPC:
            sys.exit(DISK_FULL)
        frame = traceback.extract_tb(bug.__traceback__)[-1]
        sys.exit(f"Stopped because of a {type(bug).__name__} at {Path(frame.filename).name}:{frame.lineno}.")


def _run(args: Sequence[str] | None) -> str:
    parser = Parser(prog="raven_import", allow_abbrev=False)
    commands = parser.add_subparsers(dest="step", required=True)
    for name, (_, needs) in STEPS.items():
        command = commands.add_parser(name, prog=f"raven_import {name}", allow_abbrev=False)
        for path in PATHS.keys() & set(needs):
            command.add_argument(f"--{path}", type=Path, default=PATHS[path][0], help=PATHS[path][1])
    typed = parser.parse_args(args)
    step, needs = STEPS[typed.step]
    settings = None if typed.step in WITHOUT_SETTINGS else _settings()
    return step(
        *(
            _ask(need) if need in ASKED else OURS[need](settings) if need in OURS else getattr(typed, need)
            for need in needs
        )
    )


def _settings() -> Settings:
    settings = read_settings(SETTINGS)
    set_clock(settings.time_zone)
    return settings


def _ask(need: str) -> object:
    """A line of the input."""
    question, kind = ASKED[need]
    if sys.stdin.isatty():
        line = getpass(question) if need in HIDDEN else input(question)
    else:
        line = sys.stdin.readline()
    if not (answer := line.strip("\r\n")):
        raise RefusedError(
            "A line is missing on the input. The folder of the export comes first, and then what else is asked."
        )
    return kind(answer)
