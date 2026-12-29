"""What became of a draft is feedback on the trace of the run that made it."""

import pytest

from raven.core.events import Why
from raven.telegram.api import TelegramRejected, TelegramUnknown
from tests.raven.cards import asks, card
from tests.raven.fake_telegram import Goes
from tests.raven.world import MIRA, World


@pytest.fixture
def world(new: World) -> World:
    """With traces."""
    new.settings = {"TRACES": "on"}
    new.start()
    return new.ready()


def test_a_draft_that_goes_out_after_the_tap_is_sent(world: World) -> None:
    world.draft("see you at 7")
    assert world.mlflow.feedback == {}  # Nobody knows yet.
    world.tap("Send")
    [trace] = world.mlflow.traces
    assert world.mlflow.feedback == {trace.run: ("sent", "The owner tapped Send.")}
    assert f"run={trace.run} " in world.events("draft_sent")[0]


@pytest.mark.parametrize(
    ("words", "became"),
    [
        ("Friday sounds great!\n\nWhat time were you thinking?", "sent"),  # As the button for a copy gives it.
        ("Friday sounds great! what time?", "changed"),
        ("Friday sounds great!", "changed"),  # Only a part of it.
        ("no sorry, I'm away then", "not used"),
        ("👍", "not used"),
    ],
)
def test_what_the_owner_writes_in_the_chat_shows_what_they_did_with_the_draft(
    world: World, words: str, became: str
) -> None:
    world.draft("Friday sounds great!", "What time were you thinking?")
    world.owner_writes(MIRA, words)
    world.settle()
    assert world.mlflow.became == [became]


def test_a_draft_that_the_owner_asks_to_change_is_changed_and_the_next_one_counts_for_itself(world: World) -> None:
    world.draft("a long draft")
    asks(world, card(world, MIRA, "short"), text="shorter")
    assert world.mlflow.became == ["changed"]
    world.tap("Send")
    assert world.mlflow.became == ["changed", "sent"]


def test_a_question_to_claude_about_the_chat_leaves_the_draft_open(world: World) -> None:
    world.draft("yo")
    world.agent.sdk.will("She likes tea.")
    world.replies("what does she like?")
    assert world.mlflow.became == []


def test_a_draft_that_a_new_message_replaces_is_not_used(world: World) -> None:
    world.draft("one")
    world.draft("two", text="and?")
    assert world.mlflow.became == ["not used"]
    world.claude.will_see_no_need_to_reply()
    world.writes(MIRA, "never mind")
    world.settle()
    world.wait(5)
    assert world.mlflow.became == ["not used", "not used"]


def test_a_draft_that_came_too_late_was_never_shown(world: World) -> None:
    world.claude.hold()
    world.writes(MIRA, "hi")
    world.settle()
    world.wait(5)
    world.writes(MIRA, "are you there?")
    world.settle()
    world.claude.release()
    world.settle()
    first = world.mlflow.traces[0].run
    assert world.mlflow.feedback[first] == ("not used", "The owner never saw it, because the chat went on.")


def test_a_draft_for_a_chat_that_was_deleted_meanwhile_gets_no_feedback(world: World) -> None:
    message = world.writes(MIRA, "hi")
    world.settle()
    world.claude.hold()
    world.wait(5)
    world.deletes(message)
    world.settle()
    world.claude.release()
    world.settle()
    [dropped] = world.events("result_dropped")
    assert "why=chat_gone" in dropped
    assert world.mlflow.feedback == {}


def test_a_draft_whose_card_is_gone_from_the_bot_chat_still_gets_its_feedback(world: World) -> None:
    """Such as after Telegram's auto-delete."""
    world.draft("one")
    world.telegram.bot_chat.clear()
    world.owner_writes(MIRA, "one")
    world.settle()
    assert world.mlflow.became == ["sent"]


def test_it_also_works_after_a_new_start(world: World) -> None:
    world.draft("one")
    world.start()
    world.settle()
    world.tap("Send")
    assert world.mlflow.became == ["sent"]


def test_a_draft_that_went_out_in_part_or_unclearly_was_sent(world: World) -> None:
    world.draft("one", "two")
    world.telegram.goes = [Goes(), Goes(False, TelegramRejected(400))]
    world.tap("Send")
    [how] = world.mlflow.feedback.values()
    assert how == ("sent", "The owner tapped Send, but not all of it went out at once.")
    world.owner_writes(MIRA, "something else")  # The rest isn't needed, and that changes nothing.
    world.settle()
    assert world.mlflow.became == ["sent"]
    world.draft("three", text="ok?")
    world.telegram.goes = [Goes(False, TelegramUnknown("x"))]
    world.tap("Send")
    assert [*world.mlflow.feedback.values()][1][1].endswith("nobody knows if all of it arrived.")


def test_a_refused_tap_and_a_question_say_nothing_about_a_draft(world: World) -> None:
    world.draft("one")
    world.telegram.goes = [Goes(False, TelegramRejected(400))]
    world.tap("Send")
    assert world.mlflow.became == []
    world.claude.will_ask("Are you free?")
    world.writes(MIRA, "free?")
    world.settle()
    world.wait(5)
    world.claude.will_fail(Why.DECLINED)
    world.writes(MIRA, "??")
    world.settle()
    world.wait(5)
    assert world.mlflow.became == ["not used"]  # The draft before the question, and nothing for the question.


def test_the_feedback_has_no_words_of_a_chat(world: World) -> None:
    world.draft("ZEBRA draft", text="ZEBRA question")
    world.owner_writes(MIRA, "ZEBRA words")
    world.settle()
    assert world.mlflow.feedback and "ZEBRA" not in repr(world.mlflow.feedback)
