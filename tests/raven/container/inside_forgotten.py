"""Runs in the container of the bot: the whole app with a made-up Telegram and Claude, and the real MLflow. The test says on
the input when it goes on, and looks into the volume in between. See `test_forgotten_in_docker.py`."""

import os
import sys
import time
from pathlib import Path
from typing import Any

from raven.agent.traces.to_mlflow import ToMlflow
from raven.agent.traces.trace import Trace
from tests.raven.fake_sdk import Call
from tests.raven.made_up_files import PNG
from tests.raven.world import MIRA, OWEN, World

Json = dict[str, Any]
# With signs that look different in JSON, and in JSON inside JSON.
DELETED, EDITED = 'ZEBRA "Örn" 71', 'GIRAFFE "Örn" 72'
SECOND, STAYS, OLD, NEW, STICKER = "OKAPI", "PELICAN", "MAMMOTH", "HEDGEHOG", "WOMBAT"
DAY = 24 * 60 * 60 * 10**9


def hears(world: World, text: str, person: int = MIRA) -> Json:
    """The person writes this, and a draft comes that says it too."""
    body = world.writes(person, text)
    world.claude.will(f"{text}!")
    world.settle()
    world.wait(5)
    return body


def reads_both(world: World) -> None:
    """The conversation reads both chats, and says what is in one of them."""
    reads = [Call("Read", {"file_path": f"/chats/{chat}.jsonl"}, DELETED) for chat in (MIRA, OWEN)]
    world.agent.sdk.will([*reads, DELETED])
    world.types("what did they say?")


def gives_a_sticker(world: World) -> None:
    """The bot gets a pack, and Claude says what is on its sticker."""
    its = {"file_unique_id": "same", "type": "regular", "emoji": "😂"}
    sticker = {**world.attachment("sticker", PNG)["sticker"], **its}
    world.telegram.packs["Cats"] = {"name": "Cats", "title": "Cats", "stickers": [sticker]}
    world.agent.sdk.side_will({"stickers": [{"number": 1, "shows": f"A {STICKER}."}]})
    world.push_to_bot(sticker={**sticker, "set_name": "Cats"})
    world.settle()


def made_up(text: str, began: int, as_of: int) -> Trace:
    its: Any = (text, text, {"messages": [{"text": text}]}, {"messages": [text]}, (), {}, 0.0)
    return Trace("reply", "", "a1b2c3", ("ffffff",), as_of, "s", "m", "low", began, began + 10**9, *its)


def main() -> None:
    world = World(Path("/app/data/made-up"))
    world.ready()
    world.settings = {"TRACES": "off"}
    world.start()  # So the next start is the first one with traces. Else each deletion would go on for a minute.
    traces = ToMlflow()
    world.mlflow, world.settings = traces, {"TRACES": "on"}  # type: ignore[assignment]
    world.start()

    def says(what: str) -> None:
        """Tell the test, and wait until it has looked."""
        traces.finish()
        print(what, flush=True)
        sys.stdin.readline()

    world.writes(MIRA, "stays")
    deleted, edited = hears(world, DELETED), hears(world, EDITED)
    for number in range(40):  # So many that the database moves its rows, which leaves copies.
        hears(world, f"{STAYS} {number} " + "x" * 3000, person=OWEN)
        traces.finish()  # Else too many wait, and the app drops them.
    reads_both(world)
    now = time.time_ns()
    assert traces._forgotten
    number = traces._forgotten.number
    for days, text in ((31, OLD), (29, NEW)):
        traces(made_up(text, now - days * DAY, number))
    says("all is there")
    world.edits(edited, "horse")
    world.deletes(deleted)
    world.settle()
    second = hears(world, SECOND)
    says("deleted")
    world.deletes(second)  # The test has stopped MLflow.
    world.settle()
    says("deleted while it is off")
    hears(world, f"{STAYS} at the end", person=OWEN)
    says("a new trace")
    gives_a_sticker(world)
    hears(world, "hello", person=OWEN)
    says("a sticker")
    world.types("/stickers")
    for label in ("Cats", "Remove", "Remove"):
        world.tap(label)
    says("no sticker")
    os._exit(0)  # The made-up agent has threads of its own.


if __name__ == "__main__":
    main()
