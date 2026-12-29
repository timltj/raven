"""What is edited, deleted or forgotten is gone from the traces too, also if MLflow is away at that moment. What the
conversation still knows is in `agent/traces/test_traces.py`, and what goes with a line of the memory in `memory/test_corrections.py`.
What the real MLflow then has on the disk is in `tests/raven/container/test_forgotten_in_docker.py`."""

import json
from dataclasses import replace
from typing import Any

import pytest

from raven.core.files import write_whole
from tests.raven.agent.traces.test_traces import reads
from tests.raven.stickers.test_looks import gives, pack, says
from tests.raven.stickers.test_page import removes
from tests.raven.stop import Stop
from tests.raven.world import MIRA, OWEN, World

Json = dict[str, Any]


@pytest.fixture
def world(new: World) -> World:
    """With traces."""
    new.settings = {"TRACES": "on"}
    new.start()
    return new.ready()


def text_of(world: World) -> str:
    return "\n".join(repr(each) for each in world.mlflow.traces)


def waiting(world: World) -> list[str]:
    """What must still go: the codes of chats, or what else it is."""
    gone = json.loads((world.data / "traces.json").read_text())["gone"]
    return [each["which"]["chat"] or each["which"]["what"] for each in gone if each["waits"]]


def hears(world: World, text: str = "ZEBRA", person: int = MIRA) -> Json:
    """The person writes this, and a draft comes that says it too."""
    body = world.writes(person, text)
    world.claude.will(f"{text}!")
    world.settle()
    world.wait(5)
    return body


# --- a message is edited or deleted ---


@pytest.mark.parametrize("how", ["edit", "delete"])
def test_an_edited_or_deleted_message_is_gone_from_the_traces_of_every_kind(world: World, how: str) -> None:
    world.writes(MIRA, "stays")
    body = hears(world)
    world.go("2026-12-26 20:00")  # The memory learns.
    world.agent.sdk.will([reads(MIRA), "ZEBRA"])
    world.types("what did mira say?")
    hears(world, "hello", person=OWEN)
    assert {each.kind for each in world.mlflow.traces if "ZEBRA" in repr(each)} == {"reply", "save", "conversation"}
    world.edits(body, "horse") if how == "edit" else world.deletes(body)
    world.settle()
    assert "ZEBRA" not in text_of(world)
    assert any(each.kind == "reply" and "hello" in repr(each) for each in world.mlflow.traces)  # Owen's stays.
    assert waiting(world) == []


def test_a_message_that_is_older_than_the_ones_that_raven_keeps_counts_too(world: World) -> None:
    world.settings |= {"MESSAGES_KEPT": "50"}
    world.start()
    for is_edit in (False, True):
        old = hears(world)
        for number in range(60):
            world.owner_writes(MIRA, f"{number}")
        world.settle()
        assert "ZEBRA" in text_of(world) and "ZEBRA" not in (world.data / f"chats/{MIRA}/history.jsonl").read_text()
        world.edits(old, "horse") if is_edit else world.deletes(old)
        world.settle()
        assert "ZEBRA" not in text_of(world)


def test_a_reaction_or_an_edit_without_new_words_deletes_nothing(world: World) -> None:
    body = hears(world)
    world.edits(body, "ZEBRA")
    world.settle()
    assert "ZEBRA" in text_of(world)


def test_with_a_whole_chat_the_traces_of_the_conversation_go_too(world: World) -> None:
    """Its name was on the list of the chats."""
    body = hears(world)
    hears(world, "hello", person=OWEN)
    world.types("ask Mira about the ZEBRA")
    world.deletes(body)
    world.settle()
    assert "Mira" not in text_of(world) and "ZEBRA" not in text_of(world) and "hello" in text_of(world)


def test_a_session_that_goes_on_during_the_deletion_leaves_no_trace(world: World) -> None:
    """It has the old words, and its trace comes only when it ends."""
    body = world.writes(MIRA, "ZEBRA")
    world.writes(MIRA, "stays")
    world.mlflow.waits = True  # The traces come later than the answers.
    world.settle()
    world.wait(5)
    assert "ZEBRA" in repr(world.mlflow.on_the_way)
    world.deletes(body)
    world.settle()
    world.mlflow.arrive()
    assert "ZEBRA" not in text_of(world)
    hears(world, "a new one")
    world.mlflow.arrive()
    assert "a new one" in text_of(world)  # Only what is older than the deletion stays out.


@pytest.mark.parametrize("how", ["traces were off", "the note is lost", "the note is damaged"])
def test_if_nobody_noted_it_no_trace_of_before_stays_or_comes(world: World, how: str) -> None:
    note = world.data / "traces.json"
    hears(world, "stays")
    world.claude.hold()
    hears(world)
    if how == "traces were off":
        world.settings = {"TRACES": "off"}
        world.start()
    elif how == "the note is lost":
        note.unlink()
    else:
        write_whole(note, "{")
    world.settings = {"TRACES": "on"}
    world.start()
    world.settle()
    world.claude.release()  # A session of before ends only now.
    world.settle()
    assert world.cards() and world.mlflow.traces == []
    hears(world, "hello", person=OWEN)
    assert "hello" in text_of(world)


def test_the_traces_of_an_older_raven_go_too(world: World) -> None:
    """Its conversation was another kind."""
    world.types("ZEBRA")
    old = [replace(each, kind="assistant") for each in world.mlflow.traces]
    world.mlflow.traces = old
    body = hears(world, "hi")
    world.deletes(body)
    world.settle()
    assert "ZEBRA" not in text_of(world)


# --- what is on a sticker, which no chat names ---


@pytest.mark.parametrize("how", ["the owner removes the pack", "the pack is another one now"])
def test_what_was_on_a_sticker_goes_with_it(world: World, how: str) -> None:
    pack(world, "wave", "luck")
    says(world, wave="a cat", luck="a ZEBRA")
    gives(world)
    hears(world, "hi")
    before = {each.run for each in world.mlflow.traces}
    assert {each.kind for each in world.mlflow.traces} == {"stickers", "reply"} and "ZEBRA" in text_of(world)
    if how == "the owner removes the pack":
        removes(world, "HUSH")
    else:
        pack(world, "wave", "other")
        gives(world)
    assert not before & {each.run for each in world.mlflow.traces}
    hears(world, "and?")
    assert "ZEBRA" not in text_of(world)


def test_a_new_pack_or_the_same_one_again_deletes_nothing(world: World) -> None:
    hears(world, "stays")
    pack(world, "wave")
    gives(world)
    pack(world, "wave", "luck")
    gives(world)
    assert "stays" in text_of(world)


# --- MLflow is away, or the app stops ---


def test_if_mlflow_is_away_it_goes_before_a_new_trace_comes(world: World) -> None:
    body, _ = hears(world), hears(world, "stays")
    world.mlflow.is_on = False
    world.deletes(body)
    world.settle()
    assert "ZEBRA" in text_of(world) and waiting(world) == [world.bot.log.code_of(MIRA)]
    world.start()  # The note is on the disk.
    hears(world, "hello", person=OWEN)
    assert "ZEBRA" in text_of(world)
    world.mlflow.is_on = True
    kept = world.mlflow.kept
    hears(world, "hello again", person=OWEN)
    assert "ZEBRA" not in text_of(world) and "hello again" in text_of(world) and waiting(world) == []
    assert kept.index("deleted") < kept.index("trace", kept.index("deleted"))


def test_a_start_deletes_what_was_noted_before(world: World) -> None:
    body, _ = hears(world), hears(world, "stays")
    world.mlflow.is_on = False
    world.deletes(body)
    world.settle()
    world.mlflow.is_on = True
    world.start()  # Nothing else happens.
    assert "ZEBRA" not in text_of(world)


@pytest.mark.parametrize("how", ["edit", "delete"])
def test_no_stop_loses_a_deletion(world: World, stop: Stop, how: str) -> None:
    """At every write on the way, before it and after it, with an MLflow that is away until the next start."""
    for nth in range(1, 30):
        happened = []
        for after in (False, True):
            body, _ = hears(world), hears(world, "stays")
            assert "ZEBRA" in text_of(world)
            stop.happened, world.mlflow.is_on = False, False
            world.edits(body, "horse") if how == "edit" else world.deletes(body)
            stop.at_write(nth, after)
            world.settle()
            happened.append(stop.happened)
            world.mlflow.is_on = True
            stop.restart()
            world.wait(5)
            assert "ZEBRA" not in text_of(world), (nth, after)
        if not any(happened):
            return
    raise AssertionError("the deletion never ends")


@pytest.mark.parametrize("file", ["traces.json", "app.json"])
def test_if_a_note_or_the_codes_are_lost_all_traces_go(world: World, file: str) -> None:
    """Without the secret in `app.json`, each chat has another code, and nobody finds its traces any more."""
    hears(world)
    write_whole(world.data / file, "{")
    world.start()
    assert world.mlflow.traces == []


def test_without_traces_nothing_is_noted(world: World) -> None:
    body, _ = hears(world), hears(world, "stays")
    world.mlflow.is_on = False
    world.deletes(body)
    world.settle()
    assert (world.data / "traces.json").exists()
    world.settings = {"TRACES": "off"}
    world.start()  # `./raven start` has deleted the volume by now.
    assert not (world.data / "traces.json").exists()
    world.deletes(hears(world), world.writes(MIRA, "x"))
    world.settle()
    assert not (world.data / "traces.json").exists()


def test_the_note_has_only_codes(world: World) -> None:
    body, _ = hears(world), hears(world, "stays")
    world.mlflow.is_on = False
    world.deletes(body)
    world.settle()
    text = (world.data / "traces.json").read_text()
    assert str(MIRA) not in text and "Mira" not in text and "ZEBRA" not in text
