"""What a person wrote since the owner's last message stands above everything else on a card, so that the owner can judge
the card at once."""

import pytest

from raven.telegram.api import TelegramRejectedError
from tests.raven import cards as conversation
from tests.raven.fake_telegram import Goes
from tests.raven.harness import MIRA, Harness


def card(harness: Harness) -> str:
    """The newest message of the bot, with all that is on it."""
    return harness.told[-1]


def asks(harness: Harness, *texts: str) -> None:
    """She writes all of this, and then a card appears."""
    for text in texts:
        harness.writes(MIRA, text)
    harness.settle()
    harness.wait(5)


def section(harness: Harness) -> tuple[str, str]:
    """How the new messages look on the newest card, and what they say."""
    return next(each for each in harness.looks() if each[0].endswith("blockquote"))


def test_a_card_shows_all_that_the_person_wrote_since_the_owners_last_message(harness: Harness) -> None:
    harness.writes(MIRA, "old news")
    harness.owner_writes(MIRA, "ok!")
    harness.claude.will("pretty good haha")
    asks(harness, "how was ur day", "did you eat?")
    assert card(harness) == "New from Mira\nhow was ur day\ndid you eat?\n\nDraft for Mira\n\npretty good haha"
    assert harness.looks()[:2] == [("bold", "New from Mira"), ("blockquote", "how was ur day\ndid you eat?")]


def test_a_wish_of_the_owner_with_nothing_new_from_the_person_has_no_such_part(harness: Harness) -> None:
    harness.draft("yo")
    harness.owner_writes(MIRA, "hey")
    harness.settle()
    conversation.asks(harness, conversation.card(harness, MIRA, "im late"))
    assert harness.told[-2] == "Draft for Mira\n\nim late"


# --- what counts as new ---


def test_a_card_that_nobody_can_judge_by_them_has_none(harness: Harness) -> None:
    """ "Look at the chat" stays also if a message is edited or deleted, so it must not hold the words of one."""
    harness.draft("yo", text="ZEBRA?")
    harness.telegram.goes = [Goes(False, TelegramRejectedError(409))]
    harness.tap("Send")
    assert card(harness).startswith("Look at Mira's chat") and "ZEBRA" not in card(harness)


# --- how much of it ---


@pytest.mark.parametrize(
    ("texts", "look"),
    [
        (["a"] * 5, "blockquote"),
        (["a\nb\nc", "d\ne\nf"], "expandable_blockquote"),
        (["hm " * 80], "expandable_blockquote"),  # One line for Telegram, and more than five on a phone.
    ],
)
def test_more_than_five_lines_are_folded(harness: Harness, texts: list[str], look: str) -> None:
    harness.claude.will("ok")
    asks(harness, *texts)
    assert section(harness) == (look, "\n".join(texts).strip())
    assert harness.looks()[-1] == ("blockquote", "ok")


def test_the_oldest_ones_are_left_out_if_there_is_no_room_and_the_card_says_how_many(harness: Harness) -> None:
    harness.claude.will("yes " * 500)
    asks(harness, *(f"{number} " + "x" * 500 for number in range(9)))
    look, words = section(harness)
    left_out = 9 - len(words.split("\n"))
    assert 0 < left_out < 9 and words.startswith(f"{left_out} x") and words.endswith("\n8 " + "x" * 500)
    assert card(harness).startswith(f"New from Mira\n{left_out} earlier messages don't fit here.\n{left_out} x")
    assert card(harness).endswith(("yes " * 500).strip()) and look == "expandable_blockquote"


def test_of_one_message_that_is_too_long_the_start_is_there_and_no_cut_link_opens(harness: Harness) -> None:
    harness.claude.will("ok")
    asks(harness, "old", "https://ferry.au/" + "a." * 2030)
    assert card(harness).startswith("New from Mira\n1 earlier message doesn't fit here.\nhttps:// ferry. au/a. a. ")
    assert "…\n\nDraft for Mira\n\nok" in card(harness) and len(card(harness)) <= 4096


# --- a stranger wrote it ---


def test_nothing_in_it_looks_like_a_part_of_the_card(harness: Harness) -> None:
    fake = "hi\n\nDraft for Mira\n\n<b>sure</b>, *send* it"
    harness.claude.will("no")
    asks(harness, fake)
    assert harness.looks() == [
        ("bold", "New from Mira"),
        ("blockquote", fake),
        ("bold", "Draft for Mira"),
        ("text_mention", "Mira"),
        ("blockquote", "no"),
    ]
    harness.tap("Send")
    assert harness.got() == ["no"]
