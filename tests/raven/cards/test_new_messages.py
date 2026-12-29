"""What a person wrote since the owner's last message stands above everything else on a card, so that the owner can judge
the card at once."""

import pytest

from raven.telegram.api import TelegramRejected
from tests.raven import cards as conversation
from tests.raven.fake_telegram import Goes
from tests.raven.world import MIRA, World


def card(world: World) -> str:
    """The newest message of the bot, with all that is on it."""
    return world.told[-1]


def asks(world: World, *texts: str) -> None:
    """She writes all of this, and then a card appears."""
    for text in texts:
        world.writes(MIRA, text)
    world.settle()
    world.wait(5)


def section(world: World) -> tuple[str, str]:
    """How the new messages look on the newest card, and what they say."""
    return next(each for each in world.looks() if each[0].endswith("blockquote"))


def test_a_card_shows_all_that_the_person_wrote_since_the_owners_last_message(world: World) -> None:
    world.writes(MIRA, "old news")
    world.owner_writes(MIRA, "ok!")
    world.claude.will("pretty good haha")
    asks(world, "how was ur day", "did you eat?")
    assert card(world) == "New from Mira\nhow was ur day\ndid you eat?\n\nDraft for Mira\n\npretty good haha"
    assert world.looks()[:2] == [("bold", "New from Mira"), ("blockquote", "how was ur day\ndid you eat?")]


def test_a_wish_of_the_owner_with_nothing_new_from_the_person_has_no_such_part(world: World) -> None:
    world.draft("yo")
    world.owner_writes(MIRA, "hey")
    world.settle()
    conversation.asks(world, conversation.card(world, MIRA, "im late"))
    assert world.told[-2] == "Draft for Mira\n\nim late"


# --- what counts as new ---


def test_a_card_that_nobody_can_judge_by_them_has_none(world: World) -> None:
    """ "Look at the chat" stays also if a message is edited or deleted, so it must not hold the words of one."""
    world.draft("yo", text="ZEBRA?")
    world.telegram.goes = [Goes(False, TelegramRejected(409))]
    world.tap("Send")
    assert card(world).startswith("Look at Mira's chat") and "ZEBRA" not in card(world)


# --- how much of it ---


@pytest.mark.parametrize(
    ("texts", "look"),
    [
        (["a"] * 5, "blockquote"),
        (["a\nb\nc", "d\ne\nf"], "expandable_blockquote"),
        (["hm " * 80], "expandable_blockquote"),  # One line for Telegram, and more than five on a phone.
    ],
)
def test_more_than_five_lines_are_folded(world: World, texts: list[str], look: str) -> None:
    world.claude.will("ok")
    asks(world, *texts)
    assert section(world) == (look, "\n".join(texts).strip())
    assert world.looks()[-1] == ("blockquote", "ok")


def test_the_oldest_ones_are_left_out_if_there_is_no_room_and_the_card_says_how_many(world: World) -> None:
    world.claude.will("yes " * 500)
    asks(world, *(f"{number} " + "x" * 500 for number in range(9)))
    look, words = section(world)
    left_out = 9 - len(words.split("\n"))
    assert 0 < left_out < 9 and words.startswith(f"{left_out} x") and words.endswith("\n8 " + "x" * 500)
    assert card(world).startswith(f"New from Mira\n{left_out} earlier messages don't fit here.\n{left_out} x")
    assert card(world).endswith(("yes " * 500).strip()) and look == "expandable_blockquote"


def test_of_one_message_that_is_too_long_the_start_is_there_and_no_cut_link_opens(world: World) -> None:
    world.claude.will("ok")
    asks(world, "old", "https://ferry.au/" + "a." * 2030)
    assert card(world).startswith("New from Mira\n1 earlier message doesn't fit here.\nhttps:// ferry. au/a. a. ")
    assert "…\n\nDraft for Mira\n\nok" in card(world) and len(card(world)) <= 4096


# --- a stranger wrote it ---


def test_nothing_in_it_looks_like_a_part_of_the_card(world: World) -> None:
    fake = "hi\n\nDraft for Mira\n\n<b>sure</b>, *send* it"
    world.claude.will("no")
    asks(world, fake)
    assert world.looks() == [
        ("bold", "New from Mira"),
        ("blockquote", fake),
        ("bold", "Draft for Mira"),
        ("text_mention", "Mira"),
        ("blockquote", "no"),
    ]
    world.tap("Send")
    assert world.got() == ["no"]
