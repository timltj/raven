"""What became of a draft is feedback on the trace of the run that made it."""

import pytest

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
        ("no sorry, I'm away then", "not used"),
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


def test_a_draft_that_a_new_message_replaces_is_not_used(world: World) -> None:
    world.draft("one")
    world.draft("two", text="and?")
    assert world.mlflow.became == ["not used"]
    world.claude.will_see_no_need_to_reply()
    world.writes(MIRA, "never mind")
    world.settle()
    world.wait(5)
    assert world.mlflow.became == ["not used", "not used"]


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


def test_the_feedback_has_no_words_of_a_chat(world: World) -> None:
    world.draft("ZEBRA draft", text="ZEBRA question")
    world.owner_writes(MIRA, "ZEBRA words")
    world.settle()
    assert world.mlflow.feedback and "ZEBRA" not in repr(world.mlflow.feedback)
