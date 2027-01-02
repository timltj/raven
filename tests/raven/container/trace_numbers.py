"""Shows what the usual run of each kind costs, how long it takes, and how much of its input comes from the cache.

    uv run python -m tests.raven.container.trace_numbers                    # all runs that still have a trace
    uv run python -m tests.raven.container.trace_numbers 2026-12-24T18:30   # before and after, in the time of this computer

It reads the traces of the Raven that runs here, and changes nothing. They have the real text, so this takes only the kind of a
run and its numbers out of them, and prints nothing else. Runs that failed are left out: many of them cost nothing, so an outage
would look like a saving.
"""

import json
import sys
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import datetime
from statistics import median
from typing import Any
from urllib.request import Request, urlopen

from raven.agent.traces.mlflow_exporter import EXPERIMENT, FAILED

PAGE = "http://localhost:5151"


@dataclass(frozen=True)
class Run:
    kind: str
    at: datetime
    dollars: float
    seconds: float
    given: int  # Tokens of the input, with those from the cache.
    cached: int


def read(page: str = PAGE) -> Iterator[Run]:
    found = _ask(f"{page}/api/2.0/mlflow/experiments/get-by-name?experiment_name={EXPERIMENT}")
    its = {"experiment_id": found["experiment"]["experiment_id"]}
    asks = {"locations": [{"type": "MLFLOW_EXPERIMENT", "mlflow_experiment": its}], "max_results": 100}
    while True:
        answer = _ask(f"{page}/api/3.0/mlflow/traces/search", asks)
        # MLflow gets the tags last. One without them is still on its way, or its send broke off.
        for trace in answer.get("traces", []):
            if "kind" in (tags := trace.get("tags", {})) and FAILED not in tags:
                yield _run(trace)
        if not (more := answer.get("next_page_token")):
            return
        asks["page_token"] = more


def _ask(address: str, body: Any = None) -> Any:
    request = Request(address, json.dumps(body).encode() if body else None, {"Content-Type": "application/json"})
    with urlopen(request, timeout=30) as answer:
        return json.load(answer)


def _run(trace: Any) -> Run:
    about = trace.get("trace_metadata", {})
    tokens = json.loads(about.get("mlflow.trace.tokenUsage", "{}"))
    return Run(
        trace["tags"]["kind"],
        datetime.fromisoformat(trace["request_time"]),
        json.loads(about.get("mlflow.trace.cost", "{}")).get("total_cost", 0.0),
        float(trace.get("execution_duration", "0s").removesuffix("s")),
        tokens.get("input_tokens", 0),
        tokens.get("cache_read_input_tokens", 0),
    )


def table(runs: list[Run], since: datetime | None = None) -> str:
    parts = [runs]
    lines = [f"{'kind':12}" + _HEAD]
    if since:
        parts = [[each for each in runs if each.at < since], [each for each in runs if each.at >= since]]
        lines = [f"{'':12}{'before':>{len(_HEAD)}}{'since then':>{len(_HEAD)}}", f"{'kind':12}" + _HEAD * 2]
    for kind in sorted({each.kind for each in runs}):
        lines.append(f"{kind:12}" + "".join(_usual([each for each in part if each.kind == kind]) for part in parts))
    return "\n".join(lines)


_HEAD = f"{'runs':>8}{'dollars':>9}{'seconds':>9}{'cached':>8}"


def _usual(runs: list[Run]) -> str:
    """Cost and time of the run in the middle, because a few long ones would move the average a lot. The share is of all."""
    if not runs:
        return f"{0:8}{'-':>9}{'-':>9}{'-':>8}"
    cached = sum(each.cached for each in runs) / (sum(each.given for each in runs) or 1)
    return f"{len(runs):8}{median(each.dollars for each in runs):9.3f}{median(each.seconds for each in runs):9.1f}{cached:8.0%}"


def main() -> None:
    try:
        since = datetime.fromisoformat(sys.argv[1]).astimezone() if sys.argv[1:] else None
    except ValueError:
        sys.exit(__doc__)
    try:
        print(table(list(read()), since))
    except OSError as error:
        sys.exit(f"{PAGE} gives no traces: {error}. Does Raven run, with them on?")


if __name__ == "__main__":
    main()
