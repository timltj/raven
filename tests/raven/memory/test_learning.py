"""Once a day, before the digest, Claude learns from each chat with new messages. What it may write is in
`tests/raven_agent/side/test_learn.py`."""

import json
from typing import Any

import pytest

from raven.core.events import Kind
from tests.raven.fake_sdk import Ends, Side
from tests.raven.world import MIRA, OWEN, World

CELLO = "- Plays the cello (the person wrote it, 26 Dec 2026)\n"
FAILS = Ends({"is_error": True, "api_error_status": 400})
LIMIT = Ends({"is_error": True, "api_error_status": 429})


def lessons(world: World) -> list[dict[str, Any]]:
    """What each side session for learning got."""
    return [json.loads(each.text) for each in world.agent.sdk.sides if learns(each)]


def learns(side: Side) -> bool:
    return "gone" in str(side.options.output_format)


def new_texts(asked: dict[str, Any]) -> list[str]:
    return [each["text"] for each in asked["messages"] if each["number"] > asked["learn_after"]]


def says(world: World, memory: str = CELLO) -> None:
    world.agent.sdk.side_will({"memory": memory, "gone": []})


def memory(world: World) -> dict[str, str]:
    return {path.name: path.read_text() for path in (world.agent.folder / "work/memory").iterdir()}


@pytest.fixture
def talked(world: World) -> World:
    """Mira and the owner talked in the afternoon, and all cards are done."""
    world.writes(MIRA, "I play the cello")
    world.owner_writes(MIRA, "cool")
    world.settle()
    world.wait(600)
    world.agent.sdk.sides.clear()
    return world


def test_before_the_digest_the_memory_grows_and_the_digest_names_the_chat(talked: World) -> None:
    talked.go("2026-12-26 19:59")
    assert lessons(talked) == []
    says(talked)
    talked.go("2026-12-26 20:00")
    [asked] = lessons(talked)
    assert new_texts(asked) == ["I play the cello", "cool"] and asked["memory"] == ""
    assert memory(talked)["mira-2001.md"] == CELLO and "mira-2001.md" in memory(talked)["MEMORY.md"]
    talked.go("2026-12-26 21:00")
    assert "New in my memory\nMira" in talked.told[-1]
    assert "changed=yes" in talked.events("agent_learned")[0]
    assert not [*talked.agent.folder.glob("jobs/*")]


def test_nothing_is_learned_twice_and_a_quiet_chat_costs_nothing(talked: World) -> None:
    says(talked)
    talked.go("2026-12-26 20:00")
    talked.go("2026-12-26 23:00")
    talked.start()
    talked.go("2026-12-27 21:00")
    assert len(lessons(talked)) == 1
    assert "New in my memory" not in "".join(talked.told)
    talked.owner_writes(MIRA, "and the violin?")
    talked.settle()
    talked.go("2026-12-28 20:00")
    assert new_texts(lessons(talked)[-1]) == ["and the violin?"] and lessons(talked)[-1]["memory"] == CELLO


def test_a_day_without_something_to_keep_is_not_in_the_digest(talked: World) -> None:
    talked.go("2026-12-26 20:00")
    assert len(lessons(talked)) == 1 and "changed=no" in talked.events("agent_learned")[0]
    talked.go("2026-12-26 21:00")
    assert "New in my memory" not in "".join(talked.told)


def test_a_failure_moves_nothing_on_and_comes_again_the_next_day(talked: World) -> None:
    talked.agent.sdk.side_will(FAILS)
    before = memory(talked)
    talked.go("2026-12-26 20:00")
    talked.go("2026-12-26 23:59")
    assert len(lessons(talked)) == 1 and memory(talked) == before
    talked.owner_writes(MIRA, "bye")
    talked.settle()
    says(talked)
    talked.go("2026-12-27 20:00")
    assert new_texts(lessons(talked)[-1]) == ["I play the cello", "cool", "bye"]
    assert memory(talked)["mira-2001.md"] == CELLO


def test_at_the_limit_of_the_plan_it_waits_and_goes_on_by_itself(talked: World) -> None:
    talked.owner_writes(OWEN, "hey")
    talked.settle()
    talked.agent.sdk.side_will(LIMIT)
    talked.go("2026-12-26 20:00")
    assert len(lessons(talked)) == 1
    talked.wait(300)
    talked.wait(1)
    assert len(lessons(talked)) == 3 and len(talked.events("agent_learned")) == 2


def test_an_agent_that_stops_in_the_middle_does_the_same_work_again(talked: World) -> None:
    talked.agent.hold_sides()
    talked.go("2026-12-26 20:00")
    talked.agent_stops()
    talked.settle()
    talked.agent.sdk.holds_sides = False
    talked.agent.start()
    says(talked)
    talked.wait(60)
    assert len(lessons(talked)) == 2 and memory(talked)["mira-2001.md"] == CELLO
    assert len(talked.events("agent_learned")) == 1


def test_a_bot_that_stops_in_the_middle_pays_only_once(talked: World) -> None:
    talked.agent.hold_sides()
    says(talked)
    talked.go("2026-12-26 20:00")
    talked.start()
    talked.sides_go_on()
    talked.settle()
    assert len(lessons(talked)) == 1 and memory(talked)["mira-2001.md"] == CELLO
    assert len(talked.events("agent_learned")) == 1


def test_nothing_is_learned_before_the_agent_has_the_memory_of_before(world: World) -> None:
    """Else its memory would be there already, and the one of before would be left out."""
    world.writes(MIRA, "hi")
    world.owner_writes(MIRA, "hey")
    world.settle()
    (world.data / f"chats/{MIRA}/memory").mkdir(parents=True, exist_ok=True)
    (world.data / f"chats/{MIRA}/memory/MEMORY.md").write_text("- OLD\n")
    world.new_agent()
    world.agent.stop()
    world.at("2026-12-26 20:30")
    world.start()
    world.settle()
    world.agent.start()
    says(world, f"- OLD\n{CELLO}")
    world.wait(60)
    world.wait(60)
    assert lessons(world)[0]["memory"] == "- OLD\n" and memory(world)["mira-2001.md"] == f"- OLD\n{CELLO}"


def test_its_trace_belongs_to_that_chat(world: World) -> None:
    world.settings = {"TRACES": "on"}
    world.start()
    world.owner_writes(MIRA, "hi")
    world.settle()
    world.go("2026-12-26 20:00")
    [trace] = world.mlflow.traces
    assert trace.kind == Kind.SAVE.value
    assert f"chat={trace.chats[0]} " in world.events("agent_learned")[0] and len(trace.chats) == 1


def test_over_many_days_each_message_is_learned_once(world: World) -> None:
    world.draft("yo", text="the first one")
    for day in (26, 27, 28):
        for hour in (15, 17, 20):
            world.go(f"2026-12-{day} {hour}:30")
            for person in (MIRA, OWEN):
                world.writes(person, f"{person} on {day} at {hour}")
            world.settle()
            world.wait(5)
            world.wait(60 * 60)
    learned = [text for each in lessons(world) for text in new_texts(each)]
    assert len(learned) == len(set(learned)) and "the first one" in learned
    assert {f"{MIRA} on 27 at 17", f"{OWEN} on 28 at 17"} <= {*learned}
