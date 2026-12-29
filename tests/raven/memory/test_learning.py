"""Once a day, before the digest, Claude learns from each chat with new messages. What it may write is in
`tests/raven_agent/side_sessions/test_learn.py`."""

import json
from typing import Any

import pytest

from raven.core.events import Kind
from tests.raven.fake_sdk import Ends, Side
from tests.raven.harness import MIRA, OWEN, Harness

CELLO = "- Plays the cello (the person wrote it, 26 Dec 2026)\n"
FAILS = Ends({"is_error": True, "api_error_status": 400})
LIMIT = Ends({"is_error": True, "api_error_status": 429})


def lessons(harness: Harness) -> list[dict[str, Any]]:
    """What each side session for learning got."""
    return [json.loads(each.text) for each in harness.agent.sdk.sides if learns(each)]


def learns(side: Side) -> bool:
    return "gone" in str(side.options.output_format)


def new_texts(asked: dict[str, Any]) -> list[str]:
    return [each["text"] for each in asked["messages"] if each["number"] > asked["learn_after"]]


def says(harness: Harness, memory: str = CELLO) -> None:
    harness.agent.sdk.side_will({"memory": memory, "gone": []})


def memory(harness: Harness) -> dict[str, str]:
    return {path.name: path.read_text() for path in (harness.agent.folder / "work/memory").iterdir()}


@pytest.fixture
def talked(harness: Harness) -> Harness:
    """Mira and the owner talked in the afternoon, and all cards are done."""
    harness.writes(MIRA, "I play the cello")
    harness.owner_writes(MIRA, "cool")
    harness.settle()
    harness.wait(600)
    harness.agent.sdk.sides.clear()
    return harness


def test_before_the_digest_the_memory_grows_and_the_digest_names_the_chat(talked: Harness) -> None:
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


def test_nothing_is_learned_twice_and_a_quiet_chat_costs_nothing(talked: Harness) -> None:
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


def test_a_day_without_something_to_keep_is_not_in_the_digest(talked: Harness) -> None:
    talked.go("2026-12-26 20:00")
    assert len(lessons(talked)) == 1 and "changed=no" in talked.events("agent_learned")[0]
    talked.go("2026-12-26 21:00")
    assert "New in my memory" not in "".join(talked.told)


def test_a_failure_moves_nothing_on_and_comes_again_the_next_day(talked: Harness) -> None:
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


def test_at_the_limit_of_the_plan_it_waits_and_goes_on_by_itself(talked: Harness) -> None:
    talked.owner_writes(OWEN, "hey")
    talked.settle()
    talked.agent.sdk.side_will(LIMIT)
    talked.go("2026-12-26 20:00")
    assert len(lessons(talked)) == 1
    talked.wait(300)
    talked.wait(1)
    assert len(lessons(talked)) == 3 and len(talked.events("agent_learned")) == 2


def test_its_trace_belongs_to_that_chat(harness: Harness) -> None:
    harness.settings = {"TRACES": "on"}
    harness.start()
    harness.owner_writes(MIRA, "hi")
    harness.settle()
    harness.go("2026-12-26 20:00")
    [trace] = harness.mlflow.traces
    assert trace.kind == Kind.SAVE.value
    assert f"chat={trace.chats[0]} " in harness.events("agent_learned")[0] and len(trace.chats) == 1
