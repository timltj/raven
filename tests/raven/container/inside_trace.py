"""Runs in the container of the bot: a made-up person writes and sends two files, and the whole app makes a draft with the real
agent and a made-up Claude. The owner sends it. Then Claude declines once, once the app refuses its answer, and at the end the
owner asks something. The traces go to the real MLflow beside it. It prints what the log says about the first run."""

import json
import os
import struct
import zlib
from pathlib import Path
from typing import Any

from raven.agent.traces.mlflow_exporter import MlflowExporter
from raven.core.events import Why
from tests.raven.fake_sdk import Call, drafts
from tests.raven.harness import MIRA, Harness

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


def asks(harness: Harness, text: str, *result: Any) -> None:
    if result:
        harness.claude.results.append(*result)
    harness.writes(MIRA, text)
    harness.settle()
    harness.wait(5)


def play(harness: Harness, traces: Any) -> dict[str, Any]:
    harness.ready()
    memory = harness.agent.folder / f"work/memory/mira-{MIRA}.md"
    memory.write_text(MEMORY)
    harness.mlflow, harness.settings = traces, {"TRACES": "on"}
    harness.start()
    harness.owner_writes(MIRA, "Climbing was fun, we should do that again")
    harness.sends_file(MIRA, PLAN.encode(), "plan.txt")
    harness.sends_file(MIRA, picture())
    shows = drafts("Friday sounds great!", "What time were you thinking?")
    harness.agent.sdk.side_will(THINKS, shows)
    asks(harness, "Hey! Are we still on for climbing on Friday?")
    finished = harness.events("run_finished")
    harness.tap("Send")
    asks(harness, "And bring your shoes", Why.DECLINED)
    asks(harness, "Are you there?", {"kind": "draft", "bubbles": [], "sticker": "not-there"})
    harness.agent.sdk.will([Call("WebSearch", {"query": "climbing"}, "a hall"), "There is a hall by the lake."])
    harness.types("Where can we climb?")
    return {"finished": finished}


def main() -> None:
    traces = MlflowExporter()
    report = play(Harness(Path("/app/data/made-up")), traces)
    traces.finish()
    print(json.dumps(report), flush=True)
    os._exit(0)  # The made-up agent has threads of its own.


if __name__ == "__main__":
    main()
