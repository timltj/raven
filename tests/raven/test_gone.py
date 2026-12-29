"""Any message of the bot chat can be gone at any time: Telegram's auto-delete takes it, or the owner does, and nobody
tells the app. Each test here deletes first. Then the app edits, replaces or answers the message, and nothing fails.

A new kind of message needs a test here.
"""

import pytest

from raven.core.events import Why
from tests.raven.cards import card
from tests.raven.cards.test_inbox import EVENING, digests
from tests.raven.conversation.test_questions import answers, asked
from tests.raven.harness import MIRA, Harness
from tests.raven.stickers.test_descriptions import gives
from tests.raven.stickers.test_news import named, news
from tests.raven.stickers.test_news import sends as sends_sticker


def all_goes(harness: Harness) -> None:
    """Telegram deletes the whole bot chat, also what the owner typed."""
    for message in [*harness.telegram.bot_chat, *harness.telegram.typed]:
        harness.telegram.owner_deletes(message)


def goes_on(harness: Harness, seconds: int = 0) -> None:
    """As `Harness.wait`, but an error of Telegram fails the test."""
    harness.now += seconds
    for _ in range(6):
        harness.bot.step()


def taps_what_goes(harness: Harness, label: str) -> None:
    """The owner taps a button, and its message is gone before the app gets the tap."""
    message, data = harness.button(label)
    harness.press(message, data)
    all_goes(harness)
    goes_on(harness)


def answers_what_goes(harness: Harness, text: str) -> None:
    """The same for a reply to the newest message."""
    harness.tell_bot(text, reply_to=max(harness.telegram.bot_chat))
    all_goes(harness)
    goes_on(harness)


# --- a card ---


def test_a_new_draft_takes_the_place_of_one_that_is_gone(harness: Harness) -> None:
    harness.draft("ONE")
    all_goes(harness)
    harness.claude.will("TWO")
    harness.writes(MIRA, "and?")
    goes_on(harness)
    goes_on(harness, 5)
    [shown] = harness.cards()
    assert "TWO" in shown and len(harness.told) == 1


def test_a_draft_that_is_gone_changes_when_it_can_go_no_more_and_comes_back_from_the_inbox(harness: Harness) -> None:
    harness.draft("ONE")
    all_goes(harness)
    goes_on(harness, 25 * 3600)
    assert harness.events("send_changed") and harness.cards() == []
    harness.types("/inbox")
    harness.tap("Mira")
    [shown] = harness.cards()
    assert "ONE" in shown and "Send" not in harness.labels()


def test_a_tap_on_a_draft_that_goes_still_counts(harness: Harness) -> None:
    harness.draft("ONE")
    taps_what_goes(harness, "Send")
    assert harness.got() == ["ONE"]


def test_a_reply_to_a_card_that_goes_still_counts(harness: Harness) -> None:
    harness.draft("ONE")
    harness.agent.sdk.will([card(harness, MIRA, "TWO"), "Done."])
    answers_what_goes(harness, "yes, at 8")
    assert "TWO" in harness.cards()[0] and harness.agent.sdk.prompts[-1].endswith("\nyes, at 8")


# --- a page ---


@pytest.mark.parametrize("command", ["/inbox", "/stickers"])
def test_a_tap_on_a_page_that_goes_opens_the_next_page(harness: Harness, command: str) -> None:
    harness.draft("ONE")
    gives(harness, named(harness, "Cats"))
    harness.types(command)
    page = harness.telegram.bot_chat[max(harness.telegram.bot_chat)]["markup"]["inline_keyboard"]
    for data in [button["callback_data"] for row in page for button in row if "callback_data" in button]:
        harness.types("/help")  # So nothing of the page before is left.
        harness.types(command)
        harness.press(max(harness.telegram.bot_chat), data)  # A label can be another one after a tap in the settings.
        all_goes(harness)
        goes_on(harness)
        assert len(harness.told) == 1, data


def test_the_message_about_new_packs_is_gone_when_another_one_comes_and_when_one_is_removed(harness: Harness) -> None:
    gives(harness, named(harness, "Cats"))
    all_goes(harness)
    sends_sticker(harness, named(harness, "Dogs"))
    goes_on(harness)
    assert "Cats" in news(harness)[0] and "Dogs" in news(harness)[0]
    harness.types("/stickers")
    harness.tap("Dogs")
    harness.tap("Remove")
    taps_what_goes(harness, "Remove")
    assert news(harness) == []


# --- the conversation ---


def test_a_reply_to_an_answer_that_goes_still_counts(harness: Harness) -> None:
    harness.agent.sdk.will("ONE", "TWO")
    harness.types("what is it?")
    answers_what_goes(harness, "and then?")
    assert harness.told == ["TWO"] and harness.agent.sdk.prompts[-1].endswith("\nand then?")


def test_an_answer_comes_when_all_before_it_is_gone(harness: Harness) -> None:
    harness.agent.sdk.will("ONE")
    harness.agent.hold()
    harness.types("what is it?")
    all_goes(harness)
    harness.agent_goes_on()
    goes_on(harness)
    assert harness.told == ["ONE"] and harness.telegram.live == ""
    assert {each["reply_to"] for each in harness.telegram.bot_chat.values()} == {None}


def test_an_answer_to_a_question_that_goes_still_counts(harness: Harness) -> None:
    asked(harness)
    taps_what_goes(harness, "From work")
    harness.agent_goes_on()
    goes_on(harness)
    assert answers(harness) == [{"Which Ben?": "From work"}] and harness.told[-1] == "Written."


# --- a notice ---


def test_the_next_digest_comes_when_the_last_one_is_gone(harness: Harness) -> None:
    harness.draft("ONE")
    harness.go(EVENING)
    all_goes(harness)
    harness.at("2026-12-27 21:00")
    goes_on(harness)
    assert len(digests(harness)) == 1


def test_trouble_is_over_when_its_message_is_gone(harness: Harness) -> None:
    harness.claude.will_fail(Why.PLAN_LIMIT)
    harness.writes(MIRA, "hi")
    harness.settle()
    harness.wait(5)
    all_goes(harness)
    goes_on(harness, 5 * 60)
    assert harness.events("trouble_over") and len(harness.told) == 1 and harness.cards()


def test_the_message_about_the_connection_can_be_gone(harness: Harness) -> None:
    all_goes(harness)
    harness.connect(enabled=False)
    goes_on(harness)
    all_goes(harness)
    harness.connect(can_reply=True)
    goes_on(harness)
    assert [text.split("\n")[0] for text in harness.told] == ["Connected"]


def test_the_welcome_goes_on_when_its_step_is_gone(new: Harness) -> None:
    new.pair()
    all_goes(new)
    new.connect(can_reply=True)
    goes_on(new)
    assert len(new.told) == 1 and "Get your first draft" in new.told[0]
