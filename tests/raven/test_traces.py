"""Every session is a trace, whatever it is for and however it ends, and nothing in the app waits for MLflow or fails without
it. Those of the conversation are in `agent/traces/test_traces.py`."""

from collections import Counter
from collections.abc import Callable
from pathlib import Path

import pytest

from raven.core.events import Why
from raven.core.files import write_whole
from tests.raven.agent.test_asking import the_evening_comes
from tests.raven.pages.test_status import details
from tests.raven.stickers.test_looks import gives, pack
from tests.raven.stop import Stop
from tests.raven.world import MIRA, World


@pytest.fixture
def world(new: World) -> World:
    """With traces."""
    new.settings = {"TRACES": "on"}
    new.start()
    return new.ready()


def codes(world: World, *chats: int) -> tuple[str, ...]:
    return tuple(sorted(world.bot.log.code_of(chat) for chat in chats))


def test_each_kind_of_session_has_a_trace_with_its_code_from_the_log(world: World) -> None:
    world.draft("yo")
    world.go("2026-12-26 20:00")  # The memory learns.
    world.types("who wrote?")
    pack(world, "a cat")
    gives(world)
    found = {each.kind: each.run for each in world.mlflow.traces}
    assert found.keys() == {"reply", "save", "conversation", "stickers"} and len(world.mlflow.came) == 4
    lines = world.events("run_finished", "agent_learned", "agent_answered", "stickers_seen")
    assert sorted(found.values()) == sorted({line.split("run=")[1].split()[0] for line in lines})


@pytest.mark.parametrize("why", [Why.UNUSABLE, Why.PLAN_LIMIT, Why.DECLINED])
def test_a_session_that_failed_has_a_trace_with_the_same_reason_as_the_log(world: World, why: Why) -> None:
    world.claude.will_fail(why)
    world.draft(text="hi")
    [trace] = world.mlflow.traces
    assert (trace.why, trace.chats) == (why.value, codes(world, MIRA)) and trace.about == "hi"


def test_an_answer_that_fits_but_is_worth_nothing_makes_the_trace_a_failed_one_too(world: World) -> None:
    """A draft with only a sticker that isn't there. Claude did answer, so only the app knows it."""
    world.claude.will(sticker="not-there")
    world.writes(MIRA, "hi")
    world.settle()
    world.wait(5)
    first = world.mlflow.traces[0]
    assert f"run={first.run} " in world.events("run_failed")[0] and world.mlflow.failed == {first.run: "unusable"}


def test_what_a_person_attached_is_not_in_it(world: World) -> None:
    world.sends_file(MIRA, b"ZEBRA in a text", "notes.txt")
    world.settle()
    world.wait(5)
    [trace] = world.mlflow.traces
    assert "notes.txt" in str(trace.request) and "ZEBRA" not in repr(trace)


def test_a_full_disk_at_the_end_of_a_session_leaves_one_trace(world: World, monkeypatch: pytest.MonkeyPatch) -> None:
    def full(*_: object) -> None:
        raise OSError("full")

    world.claude.hold()
    world.draft("yo")
    world.claude.release()
    with monkeypatch.context() as patch:
        patch.setattr("raven.chats.chats.write_whole", full)
        world.settle()
    world.settle()
    assert world.cards() and len(world.mlflow.came) == 1


@pytest.mark.parametrize("begins", [lambda world: world.types("hello"), the_evening_comes], ids=["answer", "learning"])
def test_a_stop_at_the_end_of_a_session_never_leaves_two_traces(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, begins: Callable[[World], object]
) -> None:
    """The same end comes again after it. Only for a draft, `DESIGN.md` says that there can be two."""
    for nth in range(1, 60):
        world = World(tmp_path / str(nth))
        world.settings = {"TRACES": "on"}
        world.start()
        world.ready()
        world.agent.hold()
        world.agent.hold_sides()
        begins(world)
        with monkeypatch.context() as patch:
            stop = Stop(world, patch)
            stop.at_moment(nth)
            world.agent_goes_on()
            world.sides_go_on()
            world.settle()
            if stop.happened:
                stop.restart()
            world.wait(60)
        world.agent.stop()
        came = Counter(each.run for each in world.mlflow.came)
        assert [*came.values()] in ([1], []) and world.events("agent_answered", "agent_learned"), nth
        if not stop.happened:
            assert came and nth > 4
            return
    pytest.fail("it always stopped")


def test_with_traces_off_nothing_is_kept(world: World) -> None:
    world.settings = {"TRACES": "off"}
    world.start()
    world.draft("yo")
    world.tap("Send")
    assert world.mlflow.traces == [] and world.got() == ["yo"]
    assert "Traces: off\n" in details(world)


def test_with_mlflow_off_all_works_as_before(world: World) -> None:
    world.mlflow.is_on = False
    world.draft("yo")
    world.tap("Send")
    assert world.got() == ["yo"] and world.mlflow.traces == []
    # It comes back, and the feedback for a trace that is missing goes nowhere.
    world.draft("two", text="and?")
    world.mlflow.is_on = True
    world.tap("Send")
    assert world.got() == ["yo", "two"] and world.mlflow.feedback == {}


def test_the_details_of_the_status_say_if_mlflow_answers(world: World) -> None:
    assert "Traces: on, and MLflow answers\n" in details(world)
    world.mlflow.is_on = False
    assert (
        "Traces: on, but MLflow doesn't answer. New traces get lost until it does. Everything else works as before.\n"
        in details(world)
    )


def test_the_log_has_nothing_of_a_trace(world: World) -> None:
    world.claude.will_fail(Why.UNUSABLE)
    world.draft("ZEBRA draft", text="ZEBRA question")
    world.wait(60)
    world.tap("Send")
    assert "ZEBRA" in repr(world.mlflow.traces) and "ZEBRA" not in "\n".join([*world.log, *world.printed])


def test_the_log_says_once_that_mlflow_is_away_and_once_that_it_is_back(world: World) -> None:
    world.mlflow.is_on = False
    for text in ("one", "two"):
        world.draft(text, text=text)
    assert len(world.events("mlflow_fails")) == 1 and world.events("mlflow_works") == []
    world.mlflow.is_on = True
    world.draft("three", text="three")
    assert len(world.events("mlflow_fails")) == len(world.events("mlflow_works")) == 1


def test_the_log_says_when_something_is_deleted_from_the_traces(world: World) -> None:
    before = len(world.events("traces_deleted"))
    world.draft("yo", text="stays")
    body = world.writes(MIRA, "ZEBRA")
    world.settle()
    assert len(world.events("traces_deleted")) == before
    world.mlflow.is_on = False
    world.deletes(body)
    world.settle()
    assert len(world.events("traces_deleted")) == before
    world.mlflow.is_on = True
    world.draft("yo", text="and?")
    assert len(world.events("traces_deleted")) == before + 1


def test_a_damaged_note_is_in_the_log_as_every_damaged_file(world: World) -> None:
    write_whole(world.data / "traces.json", "{")
    world.start()
    assert len(world.events("file_damaged")) == 1
    world.start()
    assert len(world.events("file_damaged")) == 1
