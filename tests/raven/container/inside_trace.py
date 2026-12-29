"""Runs in the container of the bot: a made-up person writes and sends two files, and the whole app makes a draft with the real
agent and a made-up Claude. The owner sends it. Then Claude declines once, once the app refuses its answer, and at the end the
owner asks something. The traces go to the real MLflow beside it. It prints what the log says about the runs."""

import json
import os
import struct
import zlib
from base64 import b64encode
from pathlib import Path
from typing import Any

from raven.agent.traces.to_mlflow import ToMlflow
from raven.core.events import Why
from tests.raven.fake_sdk import Call, drafts
from tests.raven.world import MIRA, World

PLAN = "Meet at the made-up wall at six"  # In a text that she attached.
MEMORY = "- Mira climbs on Fridays and has asked Theo along twice (Mira wrote it, 24 Dec 2026, 5001).\n"
THINKS = "She asked him along twice, and nothing says if he is free. So the draft leaves the time open."


def picture() -> bytes:
    """A small PNG of noise."""
    rows = b"".join(b"\0" + os.urandom(3 * 20) for _ in range(20))
    head = struct.pack(">IIBBBBB", 20, 20, 8, 2, 0, 0, 0)
    parts = ((b"IHDR", head), (b"IDAT", zlib.compress(rows)), (b"IEND", b""))
    return b"\x89PNG\r\n\x1a\n" + b"".join(
        struct.pack(">I", len(each)) + kind + each + struct.pack(">I", zlib.crc32(kind + each)) for kind, each in parts
    )


def asks(world: World, text: str, *result: Any) -> None:
    if result:
        world.claude.results.append(*result)
    world.writes(MIRA, text)
    world.settle()
    world.wait(5)


def play(world: World, traces: Any) -> dict[str, Any]:
    world.ready()
    memory = world.agent.folder / f"work/memory/mira-{MIRA}.md"
    memory.write_text(MEMORY)
    world.mlflow, world.settings = traces, {"TRACES": "on"}
    world.start()
    world.owner_writes(MIRA, "Climbing was fun, we should do that again")
    photo = picture()
    world.sends_file(MIRA, PLAN.encode(), "plan.txt")
    world.sends_file(MIRA, photo)
    shows = drafts("Friday sounds great!", "What time were you thinking?")
    world.agent.sdk.side_will(THINKS, shows)
    asks(world, "Hey! Are we still on for climbing on Friday?")
    finished, got = world.events("run_finished"), json.dumps(world.claude.requests[-1].content)
    world.tap("Send")
    asks(world, "And bring your shoes", Why.DECLINED)
    declined = world.events("run_failed")
    asks(world, "Are you there?", {"kind": "draft", "bubbles": [], "sticker": "not-there"})
    refused = world.events("run_failed")[len(declined) :]
    world.agent.sdk.will([Call("WebSearch", {"query": "climbing"}, "a hall"), "There is a hall by the lake."])
    world.types("Where can we climb?")
    in_the_photo = b64encode(photo)[60:120].decode()  # As it goes to Claude.
    return {
        "finished": finished,
        "failed": declined,
        "refused": refused,
        "asked": world.events("agent_answered"),
        "told": world.told,
        "attached": {PLAN: PLAN in got, in_the_photo: in_the_photo in got},
    }


def main() -> None:
    traces = ToMlflow()
    report = play(World(Path("/app/data/made-up")), traces)
    traces.finish()
    print(json.dumps({**report, "answers": traces.answers()}), flush=True)
    os._exit(0)  # The made-up agent has threads of its own.


if __name__ == "__main__":
    main()
