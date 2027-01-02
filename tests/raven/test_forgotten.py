"""What is edited, deleted or forgotten is gone from the traces too, also if MLflow is away at that moment. What the
conversation still knows is in `agent/traces/test_traces.py`, and what goes with a line of the memory in `memory/test_corrections.py`.
What the real MLflow then has on the disk is in `tests/raven/container/test_traces_in_docker.py`."""

import json
from typing import Any

import pytest

from raven.core.storage import write_whole
from tests.raven.agent.traces.test_traces import reads
from tests.raven.crash import Crash
from tests.raven.harness import MIRA, OWEN, Harness
from tests.raven.stickers.test_descriptions import gives, pack, says, searches
from tests.raven.stickers.test_page import removes

Json = dict[str, Any]


@pytest.fixture
def harness(new: Harness) -> Harness:
    """With traces."""
    new.settings = {"TRACES": "on"}
    new.start()
    return new.ready()


def text_of(harness: Harness) -> str:
    return "\n".join(repr(each) for each in harness.mlflow.traces)


def waiting(harness: Harness) -> list[str]:
    """What must still go: the codes of chats, or what else it is."""
    gone = json.loads((harness.data / "traces.json").read_text())["gone"]
    return [each["which"]["chat"] or each["which"]["what"] for each in gone if each["waits"]]


def hears(harness: Harness, text: str = "ZEBRA", person: int = MIRA) -> Json:
    """The person writes this, and a draft comes that says it too."""
    body = harness.writes(person, text)
    harness.claude.will(f"{text}!")
    harness.settle()
    harness.wait(5)
    return body


# --- a message is edited or deleted ---


@pytest.mark.parametrize("how", ["edit", "delete"])
def test_an_edited_or_deleted_message_is_gone_from_the_traces_of_every_kind(harness: Harness, how: str) -> None:
    harness.writes(MIRA, "stays")
    body = hears(harness)
    harness.go("2026-12-26 20:00")  # The memory learns.
    harness.agent.sdk.will([reads(MIRA), "ZEBRA"])
    harness.types("what did mira say?")
    hears(harness, "hello", person=OWEN)
    assert {each.kind for each in harness.mlflow.traces if "ZEBRA" in repr(each)} == {"reply", "save", "conversation"}
    harness.edits(body, "horse") if how == "edit" else harness.deletes(body)
    harness.settle()
    assert "ZEBRA" not in text_of(harness)
    assert any(each.kind == "reply" and "hello" in repr(each) for each in harness.mlflow.traces)  # Owen's stays.
    assert waiting(harness) == []


def test_a_message_that_is_older_than_the_ones_that_raven_keeps_counts_too(harness: Harness) -> None:
    harness.settings |= {"MESSAGES_KEPT": "20"}
    harness.start()
    for is_edit in (False, True):
        old = hears(harness)
        for number in range(25):
            harness.owner_writes(MIRA, f"{number}")
        harness.settle()
        assert "ZEBRA" in text_of(harness) and "ZEBRA" not in (harness.data / f"chats/{MIRA}/history.jsonl").read_text()
        harness.edits(old, "horse") if is_edit else harness.deletes(old)
        harness.settle()
        assert "ZEBRA" not in text_of(harness)


def test_a_reaction_or_an_edit_without_new_words_deletes_nothing(harness: Harness) -> None:
    body = hears(harness)
    harness.edits(body, "ZEBRA")
    harness.settle()
    assert "ZEBRA" in text_of(harness)


def test_with_a_whole_chat_the_traces_of_the_conversation_go_too(harness: Harness) -> None:
    """Its name was on the list of the chats."""
    body = hears(harness)
    hears(harness, "hello", person=OWEN)
    harness.types("ask Mira about the ZEBRA")
    harness.deletes(body)
    harness.settle()
    assert "Mira" not in text_of(harness) and "ZEBRA" not in text_of(harness) and "hello" in text_of(harness)


def test_a_session_that_goes_on_during_the_deletion_leaves_no_trace(harness: Harness) -> None:
    """It has the old words, and its trace comes only when it ends."""
    body = harness.writes(MIRA, "ZEBRA")
    harness.writes(MIRA, "stays")
    harness.mlflow.waits = True  # The traces come later than the answers.
    harness.settle()
    harness.wait(5)
    assert "ZEBRA" in repr(harness.mlflow.on_the_way)
    harness.deletes(body)
    harness.settle()
    harness.mlflow.arrive()
    assert "ZEBRA" not in text_of(harness)
    hears(harness, "a new one")
    harness.mlflow.arrive()
    assert "a new one" in text_of(harness)  # Only what is older than the deletion stays out.


def test_if_nobody_noted_it_no_trace_of_before_stays_or_comes(harness: Harness) -> None:
    hears(harness, "stays")
    harness.claude.hold()
    hears(harness)
    harness.settings = {"TRACES": "off"}
    harness.start()
    harness.settings = {"TRACES": "on"}
    harness.start()
    harness.settle()
    harness.claude.release()  # A session of before ends only now.
    harness.settle()
    assert harness.cards() and harness.mlflow.traces == []
    hears(harness, "hello", person=OWEN)
    assert "hello" in text_of(harness)


# --- what is on a sticker, which no chat names ---


def test_what_was_on_a_sticker_goes_when_the_owner_removes_the_pack(harness: Harness) -> None:
    pack(harness, "wave", "luck")
    says(harness, wave="a cat", luck="a ZEBRA")
    gives(harness)
    searches(harness, "ZEBRA")
    hears(harness, "hi")
    before = {each.run for each in harness.mlflow.traces}
    assert {each.kind for each in harness.mlflow.traces} == {"stickers", "reply"} and "ZEBRA" in text_of(harness)
    removes(harness, "HUSH")
    assert not before & {each.run for each in harness.mlflow.traces}
    hears(harness, "and?")
    assert "ZEBRA" not in text_of(harness)


# --- MLflow is away, or the app stops ---


def test_if_mlflow_is_away_it_goes_before_a_new_trace_comes(harness: Harness) -> None:
    body, _ = hears(harness), hears(harness, "stays")
    harness.mlflow.is_on = False
    harness.deletes(body)
    harness.settle()
    assert "ZEBRA" in text_of(harness) and waiting(harness) == [harness.bot.log.code_of(MIRA)]
    harness.start()  # The note is on the disk.
    hears(harness, "hello", person=OWEN)
    assert "ZEBRA" in text_of(harness)
    harness.mlflow.is_on = True
    kept = harness.mlflow.kept
    hears(harness, "hello again", person=OWEN)
    assert "ZEBRA" not in text_of(harness) and "hello again" in text_of(harness) and waiting(harness) == []
    assert kept.index("deleted") < kept.index("trace", kept.index("deleted"))


def test_no_stop_loses_a_deletion(harness: Harness, stop: Crash) -> None:
    """Right after every write on the way, with an MLflow that is away until the next start."""
    for nth in range(1, 30):
        body, _ = hears(harness), hears(harness, "stays")
        assert "ZEBRA" in text_of(harness)
        stop.happened, harness.mlflow.is_on = False, False
        harness.deletes(body)
        stop.at_write(nth, after=True)
        harness.settle()
        harness.mlflow.is_on = True
        stop.restart()
        harness.wait(5)
        assert "ZEBRA" not in text_of(harness), nth
        if not stop.happened:
            return
    raise AssertionError("the deletion never ends")


@pytest.mark.parametrize("file", ["traces.json", "app.json"])
def test_if_a_note_or_the_codes_are_lost_all_traces_go(harness: Harness, file: str) -> None:
    """Without the secret in `app.json`, each chat has another code, and nobody finds its traces any more."""
    hears(harness)
    write_whole(harness.data / file, "{")
    harness.start()
    assert harness.mlflow.traces == []


def test_the_note_has_only_codes(harness: Harness) -> None:
    body, _ = hears(harness), hears(harness, "stays")
    harness.mlflow.is_on = False
    harness.deletes(body)
    harness.settle()
    text = (harness.data / "traces.json").read_text()
    assert str(MIRA) not in text and "Mira" not in text and "ZEBRA" not in text
