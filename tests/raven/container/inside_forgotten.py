"""Runs in the container of the bot: the whole app with a made-up Telegram and Claude, and the real MLflow. The test says on
the input when it goes on, and looks into the volume in between. See `test_traces_in_docker.py`."""

import os
import sys
import time
from pathlib import Path
from typing import Any

from raven.agent.traces.mlflow_exporter import MlflowExporter
from raven.agent.traces.trace import Trace
from tests.raven.fake_sdk import Call
from tests.raven.harness import MIRA, OWEN, Harness

Json = dict[str, Any]
# With signs that look different in JSON, and in JSON inside JSON.
DELETED, EDITED = 'ZEBRA "Örn" 71', 'GIRAFFE "Örn" 72'
STAYS, OLD, NEW = "PELICAN", "MAMMOTH", "HEDGEHOG"
DAY = 24 * 60 * 60 * 10**9


def hears(harness: Harness, text: str, person: int = MIRA) -> Json:
    """The person writes this, and a draft comes that says it too."""
    body = harness.writes(person, text)
    harness.claude.will(f"{text}!")
    harness.settle()
    harness.wait(5)
    return body


def reads_both(harness: Harness) -> None:
    """The conversation reads both chats, and says what is in one of them."""
    reads = [Call("Read", {"file_path": f"/chats/{chat}.jsonl"}, DELETED) for chat in (MIRA, OWEN)]
    harness.agent.sdk.will([*reads, DELETED])
    harness.types("what did they say?")


def made_up(text: str, began: int, as_of: int) -> Trace:
    its: Any = (text, text, {"messages": [{"text": text}]}, {"messages": [text]}, (), {}, 0.0)
    return Trace("reply", "", "a1b2c3", ("ffffff",), as_of, "s", "m", "low", began, began + 10**9, *its)


def main() -> None:
    harness = Harness(Path("/app/data/made-up"))
    harness.ready()
    harness.settings = {"TRACES": "off"}
    harness.start()  # So the next start is the first one with traces. Else each deletion would go on for a minute.
    traces = MlflowExporter()
    harness.mlflow, harness.settings = traces, {"TRACES": "on"}  # type: ignore[assignment]
    harness.start()

    def says(what: str) -> None:
        """Tell the test, and wait until it has looked."""
        traces.finish()
        print(what, flush=True)
        sys.stdin.readline()

    harness.writes(MIRA, "stays")
    deleted, edited = hears(harness, DELETED), hears(harness, EDITED)
    for number in range(40):  # So many that the database moves its rows, which leaves copies.
        hears(harness, f"{STAYS} {number} " + "x" * 3000, person=OWEN)
        traces.finish()  # Else too many wait, and the app drops them.
    reads_both(harness)
    now = time.time_ns()
    assert traces._forgotten
    number = traces._forgotten.number
    for days, text in ((31, OLD), (29, NEW)):
        traces(made_up(text, now - days * DAY, number))
    says("all is there")
    harness.edits(edited, "horse")
    harness.deletes(deleted)
    harness.settle()
    says("deleted")
    os._exit(0)  # The made-up agent has threads of its own.


if __name__ == "__main__":
    main()
