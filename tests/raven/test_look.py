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
from tests.raven.harness import MIRA, Harness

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


def question(harness: Harness) -> None:
    harness.claude.will_ask("Are you free on Saturday?")
    writes(harness)


def no_draft(harness: Harness) -> None:
    harness.claude.will_fail(Why.DECLINED)
    writes(harness)


def limit(harness: Harness) -> None:
    harness.claude.will_fail(Why.PLAN_LIMIT, times=9)
    writes(harness)


def writes(harness: Harness) -> None:
    harness.writes(MIRA, "hi")
    harness.settle()
    harness.wait(5)


def digest(harness: Harness) -> None:
    harness.draft("yo")
    harness.go("2026-12-26 21:00")


SCREENS: dict[str, tuple[Callable[[Harness], object], str]] = {
    "draft": (lambda harness: harness.draft("yo"), "New from Mira"),
    "question": (question, "New from Mira"),
    "no draft": (no_draft, "New from Mira"),
    "limit": (limit, "Claude's limit is reached"),
    "digest": (digest, "Today"),
}


@pytest.mark.parametrize("screen", SCREENS)
def test_a_message_starts_with_a_bold_title(harness: Harness, screen: str) -> None:
    """The pages are in `pages/`."""
    show, title = SCREENS[screen]
    show(harness)
    assert harness.looks()[0] == ("bold", title) and harness.told[-1].startswith(f"{title}\n")


ODD = "*Mi* _ra_ `x` <b>y</b> [z](tg://user?id=1)"


def test_markup_in_a_name_or_a_message_changes_no_look(harness: Harness) -> None:
    harness.profiles[MIRA] = (ODD, "Testsurname")
    harness.draft("*ok* <i>see</i> `u`", text="**hi** <b>there</b>")
    assert harness.looks() == [
        ("bold", f"New from {ODD}"),
        ("blockquote", "**hi** <b>there</b>"),
        ("bold", f"Draft for {ODD}"),
        ("text_mention", ODD),
        ("blockquote", "*ok* <i>see</i> `u`"),
    ]
    harness.tap("Send")
    assert harness.got() == ["*ok* <i>see</i> `u`"]
