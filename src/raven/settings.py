"""All settings: their names in `.env`, their defaults, and what is right and wrong.

The bot itself has only a part of them, in a file of its own without the login of Claude: `./raven start` writes it. Nothing
else reads these files, and no folder of the app imports this file: `app.py` and `cli.py` give each part the values
that it needs. After a change of `SETTINGS`, write `.env.sample` and the table in `docs/getting-started.md` again: see
`tests/raven/test_settings_table.py`.
"""

import re
import unicodedata
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo, available_timezones

from raven.core.clock import Night
from raven.core.events import Severity

PREFIX = "RAVEN_"
NAME = re.compile(
    rf"{PREFIX}[A-Z_]{{1,40}}"
)  # Only what looks like this is shown. A token has small letters or digits.


class WrongSettingsError(Exception):
    """The app can't start. The text is safe to print: it never has a value, because that can be a misplaced token."""


@dataclass(frozen=True)
class Settings:
    telegram_token: str = field(repr=False)
    # One of the two is empty, and in the bot both are. Only the import uses them here.
    claude_token: str = field(repr=False)
    claude_api_key: str = field(repr=False)
    name: str  # Of the owner.
    time_zone: ZoneInfo
    wait: int  # Seconds from the latest message of a person to the draft. A newer message starts them again.
    messages_kept: int  # In each chat.
    digest_at: int | None  # The hour, or None for no digest.
    night: Night
    lowest: Severity  # In the log.
    traces: bool  # If each run goes to the MLflow beside the app. `./raven` reads this line too, and starts it unless it is off.


# --- what a value can be ---------------------------------------------------------------


@dataclass(frozen=True)
class Values:
    allowed: str  # As it follows "must be".
    read: Callable[[str], Any]  # Raises a `ValueError` for all others.


def _text(pattern: str, allowed: str) -> Values:
    def read(text: str) -> str:
        if not re.fullmatch(pattern, text):
            raise ValueError
        return text

    return Values(allowed, read)


def _one_of(names: Mapping[str, Any]) -> Values:
    def read(text: str) -> Any:
        found = {name.casefold(): value for name, value in names.items()}
        if text.casefold() not in found:
            raise ValueError
        return found[text.casefold()]

    return Values(f"one of {', '.join(names)}", read)


def _number(low: int, high: int) -> Values:
    def read(text: str) -> int:
        if not re.fullmatch(r"[0-9]{1,9}", text) or not low <= int(text) <= high:
            raise ValueError
        return int(text)

    return Values(f"a whole number from {low} to {high}", read)


HOUR = _number(0, 23)


def _digest(text: str) -> int | None:
    return None if text.casefold() == "off" else int(HOUR.read(text))


def _night(text: str) -> Night:
    if text.casefold() == "off":
        return Night(0, 0)
    begins, _, ends = text.partition("-")
    night = Night(HOUR.read(begins), HOUR.read(ends))
    if night.begins == night.ends:
        raise ValueError
    return night


def _name(text: str) -> str:
    """Letters of any script, and single signs that names have between them. So no other sign, line break or markup gets
    into the instructions of Claude. Words can still be more than a name, but only the owner writes `.env`."""
    parts = re.split("[ '’-]", text)
    if len(text) > 40 or not all(part and part[0].isalpha() and all(map(_is_letter, part)) for part in parts):
        raise ValueError
    return text


def _is_letter(sign: str) -> bool:
    return unicodedata.category(sign)[0] in "LM"  # M: the signs that some scripts put on a letter.


def _zone(text: str) -> ZoneInfo:
    if text not in available_timezones():
        raise ValueError
    return ZoneInfo(text)


SITE = re.compile(r"(\*\.)?([a-z0-9]([a-z0-9-]*[a-z0-9])?\.)+[a-z]([a-z0-9-]*[a-z0-9])?", re.IGNORECASE)
# Over each of them, Claude could be reached with the login of somebody else.
OF_ANTHROPIC = re.compile(r"(.*\.)?(anthropic\.com|claude\.(ai|com))", re.IGNORECASE)


def _sites(text: str) -> list[str]:
    """`./raven` writes them into the settings of the proxy, so no other sign may be in them. The last part of a name has a
    letter at its start, so an address with numbers is none."""
    names = [each.strip() for each in text.split(",")]
    if len({each.casefold() for each in names}) < len(names):  # The proxy wouldn't start.
        raise ValueError
    if not all(SITE.fullmatch(each) and not OF_ANTHROPIC.fullmatch(each) for each in names):
        raise ValueError
    return names


# Each secret goes to one company, so none may pass in the line of the other. Only the token of a bot has a ":".
BOT_TOKEN = _text(r"[0-9]+:[A-Za-z0-9_-]+", "digits, a colon and the rest, without spaces or quotes")
SECRET = r"[A-Za-z0-9._~+/=-]+"
TOKEN = _text(SECRET, "the token alone, without spaces or quotes, and not the one of the bot")
KEY = _text(SECRET, "the key alone, without spaces or quotes")
ON_OFF = _one_of({"on": True, "off": False})


# --- all settings ----------------------------------------------------------------------


@dataclass(frozen=True)
class Setting:
    short: str  # The name, without its beginning.
    default: str  # As in `.env`. Empty if there is none.
    values: Values
    meaning: str
    instead_of: str = ""  # Only one of the two can be there.
    can_be_empty: bool = False  # Without a value, there is just nothing.

    @property
    def name(self) -> str:
        return PREFIX + self.short

    @property
    def is_needed(self) -> bool:
        return not (self.default or self.instead_of or self.can_be_empty)


SETTINGS = (
    Setting("TELEGRAM_TOKEN", "", BOT_TOKEN, "The token of your bot. @BotFather in Telegram gives it to you."),
    Setting("CLAUDE_API_KEY", "", KEY, "An API key from https://platform.claude.com. You pay for what the bot uses."),
    Setting(
        "CLAUDE_TOKEN",
        "",
        TOKEN,
        "The token of your own Claude plan, only for your own private use. `claude setup-token` in Terminal makes it. "
        "First read https://code.claude.com/docs/en/legal-and-compliance.",
        instead_of="CLAUDE_API_KEY",
    ),
    Setting(
        "NAME",
        "",
        Values("a name with nothing but letters, spaces, hyphens and apostrophes, up to 40 signs", _name),
        "Your first name, as your friends write it.",
    ),
    Setting(
        "PRONOUNS",
        "",
        _text(r"[A-Za-z]{1,10}(/[A-Za-z]{1,10}){1,2}", "in the form she/her, he/him or they/them"),
        "Your pronouns. Claude uses them when it writes about you.",
    ),
    Setting(
        "TIME_ZONE",
        "",
        Values("the name of a time zone, such as Europe/Berlin", _zone),
        "Your time zone, by its name in https://en.wikipedia.org/wiki/List_of_tz_database_time_zones.",
    ),
    Setting(
        "QUIET_SECONDS", "5", _number(1, 600), "How many seconds a person must be quiet before Claude writes a draft."
    ),
    Setting("MESSAGES_KEPT", "200", _number(20, 1000), "How many of the latest messages of a chat are kept at most."),
    Setting(
        "DIGEST",
        "21",
        Values("an hour from 0 to 23, or off", _digest),
        "The hour of the digest. It waits until you have sent and tapped nothing in the bot chat for 10 minutes.",
    ),
    Setting(
        "NIGHT",
        "0-8",
        Values("two different hours from 0 to 23, such as 22-7, or off", _night),
        "The hours in which only an urgent chat makes a sound.",
    ),
    Setting(
        "TRACES",
        "on",
        ON_OFF,
        "If you can look at what Claude got, did and thought in each run, on a page that only this computer can open. It has the real text of your chats.",
    ),
    # `./raven` gives it to the proxy and to the agent, after `raven check` has looked at it here. The bot never gets it.
    Setting(
        "SITES",
        "",
        Values(
            "names of sites with commas between them, such as example.org,*.example.org, each once and with a dot, and no "
            "address with numbers and no site of Anthropic",
            _sites,
        ),
        "The sites that Claude can open, only over https. It can search the web without them. "
        "Each one is also a way out for what is in your chats. A star stands for all names below a site.",
        can_be_empty=True,
    ),
    Setting("LOG", "DEBUG", _one_of(Severity.__members__), "The lowest severity in the log."),
)
OF_CLAUDE = ("CLAUDE_API_KEY", "CLAUDE_TOKEN")  # The bot never gets these.
# Settings of an earlier version. One in an `.env` from then changes nothing, and stops no start. `raven check` names it.
GONE = {
    PREFIX + short
    for short in (
        "AGENT",
        "ASSISTANT_CODE",
        "ASSISTANT_EFFORT",
        "ASSISTANT_FILES",
        "ASSISTANT_MODEL",
        "ASSISTANT_SECONDS",
        "ASSISTANT_SESSION_TOKENS",
        "ASSISTANT_STEPS",
        "ASSISTANT_WEB",
        "EFFORT",
        "FIX_SECONDS",
        "FIX_STEPS",
        "LEARNING_AT_ONCE",
        "LOAD_SECONDS",
        "LOAD_STEPS",
        "MODEL",
        "REPLIES_AT_ONCE",
        "REPLY_FILES",
        "REPLY_SECONDS",
        "REPLY_STEPS",
        "SAVE_SECONDS",
        "SAVE_STEPS",
        "SESSION_MINUTES",
        "SESSION_TOKENS",
        "STICKERS_SECONDS",
        "STICKERS_STEPS",
        "VERSIONS_KEPT",
    )
}
OLD_LINES = (
    "These lines in .env do nothing any more, so you can delete them: {names}. You choose the model, the tools and what "
    "else Claude may do with /settings in your bot chat."
)


# --- reading ---------------------------------------------------------------------------


def read_settings(path: Path, for_bot: bool = False) -> Settings:
    """`for_bot`: the file that `./raven start` writes for the bot, and not the whole `.env`."""
    return settings_from(_text_of(path), for_bot)


def old_lines(path: Path) -> str:
    """What the owner hears about settings of an earlier version. Empty if there are none."""
    names = sorted(GONE & {line.partition("=")[0].strip() for line in _text_of(path).splitlines()})
    return OLD_LINES.format(names=", ".join(names)) if names else ""


def _text_of(path: Path) -> str:
    try:
        if path.stat().st_mode & 0o077:
            raise WrongSettingsError(f"Other accounts can open {path.name}. Type this: chmod 600 {path.name}")
        return path.read_text(encoding="utf-8", errors="replace")
    except FileNotFoundError:
        raise WrongSettingsError(f"There is no {path.name}. Type this, and fill it in: cp .env.sample .env") from None
    except OSError:
        raise WrongSettingsError(f"I can't read {path.name}.") from None


def settings_from(text: str, for_bot: bool = False) -> Settings:
    """The settings in the text of the file, or one error with all that is wrong."""
    given, wrong = _given(text)
    if for_bot and any(PREFIX + short in given for short in OF_CLAUDE):
        raise WrongSettingsError(
            "The bot got the login of Claude, and only the proxy may have it. Type this: ./raven start"
        )
    values: dict[str, Any] = {}
    in_place = {each.instead_of: each for each in SETTINGS if each.instead_of}
    for each in SETTINGS:
        other = in_place.get(each.short)
        if not (value := given.get(each.name) or each.default):
            values[each.short] = None
            is_missing = each.is_needed and not (other and given.get(other.name))
            if is_missing and not (for_bot and each.short in OF_CLAUDE):
                wrong.append(f"{each.name} is missing. {each.meaning}{f' Or use {other.name}.' if other else ''}")
            continue
        if other and given.get(other.name):
            wrong.append(f"{each.name} and {other.name} are both there. Keep only one of them.")
        try:
            values[each.short] = each.values.read(value)
        except ValueError:
            wrong.append(f"{each.name} must be {each.values.allowed}.")
    if wrong:
        raise WrongSettingsError("\n".join(["Correct this in .env:", *(f"- {each}" for each in wrong)]))
    return Settings(
        telegram_token=values["TELEGRAM_TOKEN"],
        claude_token=values["CLAUDE_TOKEN"] or "",
        claude_api_key=values["CLAUDE_API_KEY"] or "",
        name=values["NAME"],
        time_zone=values["TIME_ZONE"],
        wait=values["QUIET_SECONDS"],
        messages_kept=values["MESSAGES_KEPT"],
        digest_at=values["DIGEST"],
        night=values["NIGHT"],
        lowest=values["LOG"],
        traces=values["TRACES"],
    )


def _given(text: str) -> tuple[dict[str, str], list[str]]:
    """The value of each setting that is there, and what is wrong with the other lines that look like one."""
    known, given, wrong = {each.name for each in SETTINGS}, dict[str, str](), list[str]()
    for number, line in enumerate(text.removeprefix("\ufeff").splitlines(), 1):
        name, equals, value = (part.strip() for part in line.partition("="))
        if line.lstrip().startswith("#") or PREFIX not in name.upper() or name in GONE:
            continue
        if not equals:
            wrong.append(f'Line {number} has no "=".')
        elif name not in known:
            shown = f", {name}," if NAME.fullmatch(name) else ""
            wrong.append(f"Line {number}{shown} is no setting that I know. .env.sample has all of them.")
        elif name in given:
            wrong.append(f"{name} is there twice.")
        else:
            given[name] = value
    return given, wrong
