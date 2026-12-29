"""What became of a draft is feedback on the trace of the run that made it."""

import pytest

from raven.telegram.api import TelegramRejectedError, TelegramUnknownError
from tests.raven.cards import asks, card
from tests.raven.fake_telegram import Goes
from tests.raven.harness import MIRA, Harness


@pytest.fixture
def harness(new: Harness) -> Harness:
    """With traces."""
    new.settings = {"TRACES": "on"}
    new.start()
    return new.ready()


def test_a_draft_that_goes_out_after_the_tap_is_sent(harness: Harness) -> None:
    harness.draft("see you at 7")
    assert harness.mlflow.feedback == {}  # Nobody knows yet.
    harness.tap("Send")
    [trace] = harness.mlflow.traces
    assert harness.mlflow.feedback == {trace.run: ("sent", "The owner tapped Send.")}
    assert f"run={trace.run} " in harness.events("draft_sent")[0]


@pytest.mark.parametrize(
    ("words", "became"),
    [
        ("Friday sounds great!\n\nWhat time were you thinking?", "sent"),  # As the button for a copy gives it.
        ("Friday sounds great! what time?", "changed"),
        ("no sorry, I'm away then", "not used"),
    ],
)
def test_what_the_owner_writes_in_the_chat_shows_what_they_did_with_the_draft(
    harness: Harness, words: str, became: str
) -> None:
    harness.draft("Friday sounds great!", "What time were you thinking?")
    harness.owner_writes(MIRA, words)
    harness.settle()
    assert harness.mlflow.became == [became]


def test_a_draft_that_the_owner_asks_to_change_is_changed_and_the_next_one_counts_for_itself(harness: Harness) -> None:
    harness.draft("a long draft")
    asks(harness, card(harness, MIRA, "short"), text="shorter")
    assert harness.mlflow.became == ["changed"]
    harness.tap("Send")
    assert harness.mlflow.became == ["changed", "sent"]


def test_a_draft_that_a_new_message_replaces_is_not_used(harness: Harness) -> None:
    harness.draft("one")
    harness.draft("two", text="and?")
    assert harness.mlflow.became == ["not used"]
    harness.claude.will_see_no_need_to_reply()
    harness.writes(MIRA, "never mind")
    harness.settle()
    harness.wait(5)
    assert harness.mlflow.became == ["not used", "not used"]


def test_a_draft_that_went_out_in_part_or_unclearly_was_sent(harness: Harness) -> None:
    harness.draft("one", "two")
    harness.telegram.goes = [Goes(), Goes(False, TelegramRejectedError(400))]
    harness.tap("Send")
    [how] = harness.mlflow.feedback.values()
    assert how == ("sent", "The owner tapped Send, but not all of it went out at once.")
    harness.owner_writes(MIRA, "something else")  # The rest isn't needed, and that changes nothing.
    harness.settle()
    assert harness.mlflow.became == ["sent"]
    harness.draft("three", text="ok?")
    harness.telegram.goes = [Goes(False, TelegramUnknownError("x"))]
    harness.tap("Send")
    assert [*harness.mlflow.feedback.values()][1][1].endswith("nobody knows if all of it arrived.")


def test_the_feedback_has_no_words_of_a_chat(harness: Harness) -> None:
    harness.draft("ZEBRA draft", text="ZEBRA question")
    harness.owner_writes(MIRA, "ZEBRA words")
    harness.settle()
    assert harness.mlflow.feedback and "ZEBRA" not in repr(harness.mlflow.feedback)
