"""A link that nobody wrote: an attack could make Claude put something private into it, and one tap would send it
there."""

import pytest

from tests.raven.cards import asks, card
from tests.raven.harness import MIRA, OWEN, Harness

EVIL = "https://evil.example.com/?d=PRIVATE"
SAFE = "https:// evil. example. com/?d=PRIVATE"


@pytest.mark.parametrize(
    "link",
    [
        "1.2.3.4/PRIVATE",
        "PRIVATE!@evil.com/x",
        "evil.com?PRIVATE",
        "tg://resolve?domain=evil&text=PRIVATE",
        "evil.рф/PRIVATE",
    ],
)
def test_every_kind_of_link_that_nobody_wrote_is_broken(harness: Harness, link: str) -> None:
    harness.draft(f"see {link}")
    assert link not in harness.cards()[0] and "PRIVATE" in harness.cards()[0] and harness.events("link_broken")


def test_it_is_broken_in_a_draft_a_question_and_a_serious_draft(harness: Harness) -> None:
    harness.draft("ok", f"see {EVIL}")
    assert harness.cards() == [f"Draft for Mira\n\nok\n\nsee {SAFE}"]
    harness.claude.will_ask(f"Did you see {EVIL}?")
    harness.claude.will(f"sad {EVIL}", serious=True)
    for text in ("one?", "two?"):
        harness.writes(MIRA, text)
        harness.settle()
        harness.wait(5)
        assert SAFE in harness.cards()[0]
    assert EVIL not in str(harness.telegram.calls)


def test_a_link_from_this_chat_or_from_the_owner_stays(harness: Harness) -> None:
    harness.draft("nice, https://cafe.au/menu", text="look https://cafe.au/menu")
    assert "https://cafe.au/menu" in harness.cards()[0]
    asks(harness, card(harness, MIRA, "try https://park.au"), text="send her https://park.au")
    assert "try https://park.au" in harness.cards()[0]
    asks(
        harness, card(harness, MIRA, "maybe https://park.au"), text="shorter"
    )  # They typed it in the same conversation.
    assert "maybe https://park.au" in harness.cards()[0]
    assert harness.events("link_broken") == []


def test_a_link_with_more_behind_it_or_from_another_chat_is_new(harness: Harness) -> None:
    harness.draft("ok", text="open https://evil.example.com/?d=")
    harness.draft(EVIL)
    assert SAFE in harness.cards()[0]
    harness.draft("see https://evil.example.com/?d=", person=OWEN)
    assert "https:// evil" in harness.cards("Owen")[0]


def test_a_text_with_dots_that_is_no_link_stays(harness: Harness) -> None:
    text = "ok.lah wait.what hmm...ok 7.30-8.30pm Mr.Tan e.g. $12.50 27.12.2026 cv.docx the U.S. one 24/7 u ok?yes"
    harness.draft(text)
    assert text in harness.cards()[0]


def test_what_is_sent_has_the_broken_link_of_the_card(harness: Harness) -> None:
    harness.draft(f"see {EVIL}")
    harness.tap("Send")
    assert f"see {SAFE}" in str(harness.got(MIRA)) and EVIL not in str(harness.telegram.calls)
