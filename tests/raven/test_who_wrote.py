"""Nobody can pass as the owner. People choose their own names in Telegram, so a name never says who wrote a message."""

import json
from typing import Any

import pytest

from tests.raven.harness import MIRA, Harness

Json = dict[str, Any]
NAMES = ["Theo", "owner"]


def they_chat(harness: Harness, name: str) -> None:
    harness.profiles[MIRA] = (name, "Testsurname")
    harness.writes(MIRA, "hers one")
    harness.now += 1
    harness.owner_writes(MIRA, "his two")
    harness.now += 1
    harness.owner_writes(MIRA, "forwarded three", forward_origin={"type": "user"})
    harness.now += 1
    harness.writes(MIRA, "hers four")
    harness.settle()
    harness.wait(5)


def check(messages: list[Json], name: str) -> None:
    about = [{key: value for key, value in each.items() if key not in ("number", "at", "text")} for each in messages]
    hers, theirs, not_their_words, hers_again = about
    assert hers == hers_again and hers not in (theirs, not_their_words)
    assert [each["by"] for each in messages] == ["person", "owner", "owner, not their words", "person"]
    assert name not in hers.values()


@pytest.mark.parametrize("name", NAMES)
def test_a_person_with_any_name_never_looks_like_the_owner_in_a_chat(harness: Harness, name: str) -> None:
    they_chat(harness, name)
    [request] = harness.claude.requests
    assert request.data["person"] == name
    check(request.data["messages"], name)


@pytest.mark.parametrize("name", NAMES)
def test_a_person_with_any_name_never_looks_like_the_owner_in_the_history(harness: Harness, name: str) -> None:
    they_chat(harness, name)
    history = (harness.data / f"history/{MIRA}.jsonl").read_text().splitlines()
    index = json.loads((harness.data / "history/index.json").read_text())
    assert name in str(index)
    check([each for line in history if "text" in (each := json.loads(line))], name)
