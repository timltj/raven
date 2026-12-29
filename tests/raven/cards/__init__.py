"""Cards that Claude makes in the conversation, for the tests of all features."""

import json
from typing import Any

from tests.raven.fake_sdk import Uses
from tests.raven.world import World


def version(world: World, person: int) -> str:
    """As Claude reads it."""
    last = (world.data / f"history/{person}.jsonl").read_text().splitlines()[-1]
    found: str = json.loads(last)["version"]
    return found


def card(world: World, person: int, *parts: str, **fields: Any) -> Uses:
    """Claude reads the chat, and then shows this card."""
    its = {"shows": "draft", "parts": [{"text": each} for each in parts], **fields}
    return Uses("card", lambda: {"chat": person, "version": version(world, person), **its})


def asks(world: World, *results: Any, text: str = "tell mira I'm late") -> str:
    """The owner types this. Returns what the last tool said to Claude."""
    world.agent.sdk.will([*results])
    world.types(text)
    return world.agent.sdk.heard[-1]
