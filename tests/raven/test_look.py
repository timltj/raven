"""How the messages of the bot look: a bold title, no emoji, and nothing that a name or a message could change."""

import ast
import re
from collections.abc import Callable
from pathlib import Path

import pytest

import raven
from raven.cards.reactions import ALLOWED
from raven.core.emoji import AS_PICTURE
from raven.core.events import Why
from tests.raven.world import MIRA, World

APP = Path(raven.__file__).parent
# What Unicode has as pictures, and the sign that turns another one into a picture.
EMOJI = re.compile("[\u2190-\u21ff\u2300-\u27bf\u2900-\u2bff\u3030\u303d\u3297\u3299\ufe0f\U0001f000-\U0001faff]")
# The first one only compares signs, and is in no message. The second one is the sign for a reply on a card, and the last
# one has the reactions that a card can suggest.
NO_TEXT = {
    ("core/emoji.py", AS_PICTURE),
    ("cards/card_text.py", "↩ to "),
    ("cards/reactions.py", ALLOWED),
}


def test_no_text_and_no_button_of_the_bot_has_an_emoji() -> None:
    """Whatever the bot says comes from a text in its code, so this looks at all of them."""
    texts = [
        (str(path.relative_to(APP)), node.value)
        for path in APP.rglob("*.py")
        for node in ast.walk(ast.parse(path.read_text()))
        if isinstance(node, ast.Constant) and isinstance(node.value, str)
    ]
    assert len(texts) > 1000
    assert {(file, text) for file, text in texts if EMOJI.search(text)} - NO_TEXT == set()


def question(world: World) -> None:
    world.claude.will_ask("Are you free on Saturday?")
    writes(world)


def no_draft(world: World) -> None:
    world.claude.will_fail(Why.DECLINED)
    writes(world)


def limit(world: World) -> None:
    world.claude.will_fail(Why.PLAN_LIMIT, times=9)
    writes(world)


def writes(world: World) -> None:
    world.writes(MIRA, "hi")
    world.settle()
    world.wait(5)


def digest(world: World) -> None:
    world.draft("yo")
    world.go("2026-12-26 21:00")


SCREENS: dict[str, tuple[Callable[[World], object], str]] = {
    "draft": (lambda world: world.draft("yo"), "New from Mira"),
    "question": (question, "New from Mira"),
    "no draft": (no_draft, "New from Mira"),
    "limit": (limit, "Claude's limit is reached"),
    "digest": (digest, "Today"),
}


@pytest.mark.parametrize("screen", SCREENS)
def test_a_message_starts_with_a_bold_title(world: World, screen: str) -> None:
    """The pages are in `pages/`."""
    show, title = SCREENS[screen]
    show(world)
    assert world.looks()[0] == ("bold", title) and world.told[-1].startswith(f"{title}\n")


ODD = "*Mi* _ra_ `x` <b>y</b> [z](tg://user?id=1)"


def test_markup_in_a_name_or_a_message_changes_no_look(world: World) -> None:
    world.profiles[MIRA] = (ODD, "Testsurname")
    world.draft("*ok* <i>see</i> `u`", text="**hi** <b>there</b>")
    assert world.looks() == [
        ("bold", f"New from {ODD}"),
        ("blockquote", "**hi** <b>there</b>"),
        ("bold", f"Draft for {ODD}"),
        ("text_mention", ODD),
        ("blockquote", "*ok* <i>see</i> `u`"),
    ]
    world.tap("Send")
    assert world.got() == ["*ok* <i>see</i> `u`"]
