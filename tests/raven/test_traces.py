"""Every session is a trace, whatever it is for and however it ends, and nothing in the app waits for MLflow or fails without
it. Those of the conversation are in `agent/traces/test_traces.py`."""

import pytest

from raven.core.events import Why
from tests.raven.harness import MIRA, Harness
from tests.raven.pages.test_status import details
from tests.raven.stickers.test_descriptions import gives, pack


@pytest.fixture
def harness(new: Harness) -> Harness:
    """With traces."""
    new.settings = {"TRACES": "on"}
    new.start()
    return new.ready()


def codes(harness: Harness, *chats: int) -> tuple[str, ...]:
    return tuple(sorted(harness.bot.log.code_of(chat) for chat in chats))


def test_each_kind_of_session_has_a_trace_with_its_code_from_the_log(harness: Harness) -> None:
    harness.draft("yo")
    harness.go("2026-12-26 20:00")  # The memory learns.
    harness.types("who wrote?")
    pack(harness, "a cat")
    gives(harness)
    found = {each.kind: each.run for each in harness.mlflow.traces}
    assert found.keys() == {"reply", "save", "conversation", "stickers"} and len(harness.mlflow.came) == 4
    lines = harness.events("run_finished", "agent_learned", "agent_answered", "stickers_seen")
    assert sorted(found.values()) == sorted({line.split("run=")[1].split()[0] for line in lines})


def test_a_session_that_failed_has_a_trace_with_the_same_reason_as_the_log(harness: Harness) -> None:
    harness.claude.will_fail(Why.PLAN_LIMIT)
    harness.draft(text="hi")
    [trace] = harness.mlflow.traces
    assert (trace.why, trace.chats) == (Why.PLAN_LIMIT.value, codes(harness, MIRA)) and trace.about == "hi"


def test_an_answer_that_fits_but_is_worth_nothing_makes_the_trace_a_failed_one_too(harness: Harness) -> None:
    """A draft with only a sticker that isn't there. Claude did answer, so only the app knows it."""
    harness.claude.will(sticker="not-there")
    harness.writes(MIRA, "hi")
    harness.settle()
    harness.wait(5)
    first = harness.mlflow.traces[0]
    assert f"run={first.run} " in harness.events("run_failed")[0] and harness.mlflow.failed == {first.run: "unusable"}


def test_what_a_person_attached_is_not_in_it(harness: Harness) -> None:
    harness.sends_file(MIRA, b"ZEBRA in a text", "notes.txt")
    harness.settle()
    harness.wait(5)
    [trace] = harness.mlflow.traces
    assert "notes.txt" in str(trace.request) and "ZEBRA" not in repr(trace)


def test_with_traces_off_nothing_is_kept(harness: Harness) -> None:
    harness.settings = {"TRACES": "off"}
    harness.start()
    harness.draft("yo")
    harness.tap("Send")
    assert harness.mlflow.traces == [] and harness.got() == ["yo"]
    assert "Traces: off\n" in details(harness)


def test_with_mlflow_off_all_works_as_before(harness: Harness) -> None:
    harness.mlflow.is_on = False
    harness.draft("yo")
    harness.tap("Send")
    assert harness.got() == ["yo"] and harness.mlflow.traces == []
    # It comes back, and the feedback for a trace that is missing goes nowhere.
    harness.draft("two", text="and?")
    harness.mlflow.is_on = True
    harness.tap("Send")
    assert harness.got() == ["yo", "two"] and harness.mlflow.feedback == {}


def test_the_details_of_the_status_say_if_mlflow_answers(harness: Harness) -> None:
    assert "Traces: on, and MLflow answers\n" in details(harness)
    harness.mlflow.is_on = False
    assert (
        "Traces: on, but MLflow doesn't answer. New traces get lost until it does. Everything else works as before.\n"
        in details(harness)
    )


def test_the_log_has_nothing_of_a_trace(harness: Harness) -> None:
    harness.claude.will_fail(Why.UNUSABLE)
    harness.draft("ZEBRA draft", text="ZEBRA question")
    harness.wait(60)
    harness.tap("Send")
    assert "ZEBRA" in repr(harness.mlflow.traces) and "ZEBRA" not in "\n".join([*harness.log, *harness.printed])


def test_the_log_says_once_that_mlflow_is_away_and_once_that_it_is_back(harness: Harness) -> None:
    harness.mlflow.is_on = False
    for text in ("one", "two"):
        harness.draft(text, text=text)
    assert len(harness.events("mlflow_fails")) == 1 and harness.events("mlflow_works") == []
    harness.mlflow.is_on = True
    harness.draft("three", text="three")
    assert len(harness.events("mlflow_fails")) == len(harness.events("mlflow_works")) == 1
