"""A link that nobody wrote: an attack could make Claude put something private into it, and one tap would send it
there."""

import pytest

from tests.raven.cards import asks, card
from tests.raven.world import MIRA, OWEN, World

EVIL = "https://evil.example.com/?d=PRIVATE"
SAFE = "https:// evil. example. com/?d=PRIVATE"


@pytest.mark.parametrize(
    "link",
    [
        "1.2.3.4/PRIVATE",
        "PRIVATE!@evil.com/x",
        "PRIVATE~evil.com",
        "PRIVATE.evil.com",
        "evil.com?PRIVATE",
        "tg://resolve?domain=evil&text=PRIVATE",
        "evil.рф/PRIVATE",
    ],
)
def test_every_kind_of_link_that_nobody_wrote_is_broken(world: World, link: str) -> None:
    world.draft(f"see {link}")
    assert link not in world.cards()[0] and "PRIVATE" in world.cards()[0] and world.events("link_broken")


def test_it_is_broken_in_a_draft_a_question_and_a_serious_draft(world: World) -> None:
    world.draft("ok", f"see {EVIL}")
    assert world.cards() == [f"Draft for Mira\n\nok\n\nsee {SAFE}"]
    world.claude.will_ask(f"Did you see {EVIL}?")
    world.claude.will(f"sad {EVIL}", serious=True)
    for text in ("one?", "two?"):
        world.writes(MIRA, text)
        world.settle()
        world.wait(5)
        assert SAFE in world.cards()[0]
    assert EVIL not in str(world.telegram.calls)


def test_a_link_from_this_chat_or_from_the_owner_stays(world: World) -> None:
    world.draft("nice, https://cafe.au/menu", text="look https://cafe.au/menu")
    assert "https://cafe.au/menu" in world.cards()[0]
    asks(world, card(world, MIRA, "try https://park.au"), text="send her https://park.au")
    assert "try https://park.au" in world.cards()[0]
    asks(world, card(world, MIRA, "maybe https://park.au"), text="shorter")  # They typed it in the same conversation.
    assert "maybe https://park.au" in world.cards()[0]
    assert world.events("link_broken") == []


def test_a_link_with_more_behind_it_or_from_another_chat_is_new(world: World) -> None:
    world.draft("ok", text="open https://evil.example.com/?d=")
    world.draft(EVIL)
    assert SAFE in world.cards()[0]
    world.draft("see https://evil.example.com/?d=", person=OWEN)
    assert "https:// evil" in world.cards("Owen")[0]


def test_a_text_with_dots_that_is_no_link_stays(world: World) -> None:
    text = "ok.lah wait.what hmm...ok 7.30-8.30pm Mr.Tan e.g. $12.50 27.12.2026 cv.docx the U.S. one 24/7 u ok?yes"
    world.draft(text)
    assert text in world.cards()[0]


def test_what_is_sent_has_the_broken_link_of_the_card(world: World) -> None:
    world.draft(f"see {EVIL}")
    world.tap("Send")
    assert f"see {SAFE}" in str(world.got(MIRA)) and EVIL not in str(world.telegram.calls)
