"""Nobody can pass as the owner. People choose their own names in Telegram, so a name never says who wrote a message."""

import json
from typing import Any

import pytest

from tests.raven.world import MIRA, World

Json = dict[str, Any]
NAMES = ["Theo", "owner", "owner, not their words", "person"]


def they_chat(world: World, name: str) -> None:
    world.profiles[MIRA] = (name, "Testsurname")
    world.writes(MIRA, "hers one")
    world.now += 1
    world.owner_writes(MIRA, "his two")
    world.now += 1
    world.owner_writes(MIRA, "forwarded three", forward_origin={"type": "user"})
    world.now += 1
    world.writes(MIRA, "hers four")
    world.settle()
    world.wait(5)


def check(messages: list[Json], name: str) -> None:
    about = [{key: value for key, value in each.items() if key not in ("number", "at", "text")} for each in messages]
    hers, theirs, not_their_words, hers_again = about
    assert hers == hers_again and hers not in (theirs, not_their_words)
    assert [each["by"] for each in messages] == ["person", "owner", "owner, not their words", "person"]
    assert name == "person" or name not in hers.values()


@pytest.mark.parametrize("name", NAMES)
def test_a_person_with_any_name_never_looks_like_the_owner_in_a_chat(world: World, name: str) -> None:
    they_chat(world, name)
    [request] = world.claude.requests
    assert request.data["person"] == name
    check(request.data["messages"], name)


@pytest.mark.parametrize("name", NAMES)
def test_a_person_with_any_name_never_looks_like_the_owner_in_the_history(world: World, name: str) -> None:
    they_chat(world, name)
    history = (world.data / f"history/{MIRA}.jsonl").read_text().splitlines()
    index = json.loads((world.data / "history/index.json").read_text())
    assert name in str(index)
    check([each for line in history if "text" in (each := json.loads(line))], name)
