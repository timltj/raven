"""`/settings`: which model and effort Raven has, which tools and skills, and if the thinking is shown. The model and the effort
are on the first page, because they are what the owner changes most.

The agent stores all of it and says what can be chosen, so each page asks it first. Each button names what it leads to
and never "the other one", so a double tap changes nothing.
"""

from collections.abc import Callable
from typing import Literal, get_args

from raven.agent.client import AgentAwayError, AgentClient
from raven.core.events import Button
from raven.telegram.bot_chat import MENU, BotChat
from raven.telegram.links import break_links
from raven.telegram.pagination import MOST, TO_HELP, arrows, one_page
from raven.telegram.rich_text import RichText, bold, lines, paragraphs, title
from raven_interface.work import Choices, Settings

Row = list[tuple[str, str]]
What = Literal["model", "effort"]
TOOLS, SKILLS = "tools", "skills"  # The pages behind the first one.
TO_SETTINGS = [("‹ Settings", Button.SETTINGS.value)]
AWAY = lines(title("I can't open the settings right now"), "Try it again in a minute.")
SAVED = "Saved. It counts from your next message."
NOT_SAVED = "That didn't work."
ABOUT_EFFORT = (
    "With more effort I think longer. That helps with hard questions, but takes more time and more of your plan."
)
ABOUT_TOOLS = (
    "Tap one to turn it on or off. Without files, I can't look into your chats when you ask me something. And as long as I "
    "can run commands, I can also get to the web with them."
)
ABOUT_SKILLS = (
    "A skill tells me how to do one kind of task, and I read it when I need it. Tap one to turn it on or off. Want a new "
    'one? Just say so, such as "make a skill for this".'
)
LONGEST_ABOUT = 250  # Of one skill. So a full page fits into one message.


class SettingsPage:
    def __init__(self, client: AgentClient, bot_chat: BotChat, on_changed: Callable[[], object]) -> None:
        self._client = client
        self._bot_chat = bot_chat
        self._on_changed = on_changed

    def show(self) -> None:
        self._open("", None)

    def on_open(self, values: list[str], message: int) -> str:
        self._open(values[0] if values else "", message, int(values[1]) if len(values) > 1 else 0)
        return ""

    def on_choose(self, values: list[str], message: int) -> str:
        what, value = values[0], ":".join(values[1:])
        try:
            before = self._client.choices().settings
            choices = self._client.choose(_changed(before, what, value))
        except AgentAwayError:  # Or it refused, because this can't be chosen any more.
            self._open("", message)
            return NOT_SAVED
        self._on_changed()
        names = [each.id for each in choices.skills]
        number = names.index(value) // MOST if value in names else 0
        self._show(_page_of(what), choices, message, number)
        return SAVED

    def _open(self, page: str, message: int | None, number: int = 0) -> None:
        try:
            choices = self._client.choices()
        except AgentAwayError:
            self._bot_chat.put(MENU, AWAY, [TO_HELP], message=message)
            return
        self._show(page, choices, message, number)

    def _show(self, page: str, choices: Choices, message: int | None, number: int = 0) -> None:
        """`number` is for a list that has several pages."""
        text, rows = _skills(choices, number) if page == SKILLS else (_tools if page == TOOLS else _front)(choices)
        self._bot_chat.put(MENU, text, rows, message=message)


def _changed(before: Settings, what: str, value: str) -> Settings:
    if what in ("on", "off"):
        others = [each for each in before.tools_off if each != value]
        return before.model_copy(update={"tools_off": others if what == "on" else [*others, value]})
    if what in ("skill_on", "skill_off"):
        others = [each for each in before.skills_off if each != value]
        return before.model_copy(update={"skills_off": others if what == "skill_on" else [*others, value]})
    if what == "thinking":
        return before.model_copy(update={"shows_thinking": value == "on"})
    return before.model_copy(update={what: value}) if what in get_args(What) else before


def _page_of(what: str) -> str:
    if what in ("on", "off"):
        return TOOLS
    return SKILLS if what in ("skill_on", "skill_off") else ""


def _front(choices: Choices) -> tuple[RichText, list[Row]]:
    its = choices.settings
    now = next((each for each in choices.models if each.id == its.model), None)
    off = [each.name for each in choices.tools if each.id in its.tools_off]
    off += [each.id for each in choices.skills if each.id in its.skills_off]
    text = paragraphs(
        lines(title("Settings"), "What you change here counts from your next message."),
        lines(
            bold("Model") + f": {now.name if now else its.model}, {its.effort} effort. I use it for all that I do.",
            bold("Turned off") + f": {', '.join(off) or 'nothing'}",
        ),
        lines(*(f"{each.name}: {each.about}" for each in choices.models)),
        ABOUT_EFFORT,
    )
    models = [(_ticked(each.name, each.id == its.model), _choose("model", each.id)) for each in choices.models]
    efforts = [(_ticked(each, each == its.effort), _choose("effort", each)) for each in (now.efforts if now else [])]
    shows = its.shows_thinking
    return text, [
        *_in_rows(models),
        *_in_rows(efforts),
        [("What I can use", _to(TOOLS)), ("My skills", _to(SKILLS))],
        [(f"Show my thinking: {'on' if shows else 'off'}", _choose("thinking", "off" if shows else "on"))],
        TO_HELP,
    ]


def _tools(choices: Choices) -> tuple[RichText, list[Row]]:
    off = choices.settings.tools_off
    rows = [
        [(f"{each.name}: {'off' if each.id in off else 'on'}", _choose("on" if each.id in off else "off", each.id))]
        for each in choices.tools
    ]
    return lines(title("What I can use"), ABOUT_TOOLS), [*rows, TO_SETTINGS]


def _skills(choices: Choices, number: int) -> tuple[RichText, list[Row]]:
    off = choices.settings.skills_off
    shown, number, count = one_page(choices.skills, number)
    rows = [
        [
            (
                f"{each.id}: {'off' if each.id in off else 'on'}",
                _choose("skill_on" if each.id in off else "skill_off", each.id),
            )
        ]
        for each in shown
    ]
    text = paragraphs(
        lines(title("My skills"), ABOUT_SKILLS),
        *(lines(bold(each.id) + ("" if each.is_ours else " (made for you)"), _plain(each.about)) for each in shown),
    )
    return text, [*rows, *arrows(number, count, _to(SKILLS)), TO_SETTINGS]


def _plain(about: str) -> str:
    """Claude wrote it, perhaps with words of a stranger. So it is one line, and no link in it opens."""
    line = break_links(" ".join(about.split()))
    return line if len(line) <= LONGEST_ABOUT else f"{line[: LONGEST_ABOUT - 1]}…"


def _ticked(label: str, is_chosen: bool) -> str:
    return f"• {label}" if is_chosen else label


def _in_rows(buttons: Row) -> list[Row]:
    return [buttons[start : start + 3] for start in range(0, len(buttons), 3)]


def _to(page: str) -> str:
    return f"{Button.SETTINGS}:{page}"


def _choose(what: str, value: str) -> str:
    return f"{Button.CHOOSE}:{what}:{value}"
