"""The agent's own shell can't open the page with the traces: no name, no address and no container leads there. With the images,
the networks and the real MLflow of `compose.yaml`. That the proxy leads there neither is in `test_proxy_in_docker.py`."""

import json
import sys
from collections.abc import Iterator
from typing import Any
from urllib.request import Request, urlopen
from uuid import uuid4

import pytest

from tests.conftest import Build
from tests.raven.container.made_up_trace import MadeUp
from tests.raven.container.run import docker

PORT = 5464
SECRET = "WORD-TRACE"
AGENT = """
  agent:
    image: {name}-agent:test
    container_name: {name}-agent
    command: [sleep, infinity]
    volumes: !override []
  open:  # The same, but in an ordinary network.
    image: {name}-agent:test
    container_name: {name}-open
    command: [sleep, infinity]
    networks: [page]
"""
# As `ToMlflow` sends it, with a step within a step.
SENDS = f"""
from raven.agent.traces.to_mlflow import ToMlflow
from raven.agent.traces.trace import Step, Trace
import time
now = time.time_ns()
steps = (
    Step("Claude", now, now + 1, result={{"text": "{SECRET}"}}, id="a"),
    Step("Agent", now + 1, now + 9, given={{}}, id="b"),
    Step("Read", now + 2, now + 3, given={{}}, id="c", within="b"),
)
traces = ToMlflow()
traces(Trace("conversation", "", "a1b2c3", (), 1, "s", "m", "low", now, now + 9, "", "", {{}}, "", steps, {{}}, 0.1))
traces.finish()
assert not traces.is_away
"""
TRIES = """
import json, sys, urllib.request, urllib.error
found = {}
for host in sys.argv[1:]:
    asks = urllib.request.Request(f"http://{host}/health", headers={"Host": "localhost:5000"})
    try:
        found[host] = urllib.request.urlopen(asks, timeout=5).status
    except urllib.error.HTTPError as error:
        found[host] = error.code
    except OSError as error:
        found[host] = 0
print(json.dumps(found))
"""


@pytest.fixture(scope="module")
def made_up(build: Build) -> Iterator[MadeUp]:
    its = MadeUp(f"raven-test-14-{uuid4().hex[:8]}", PORT)
    its._otherwise = its._otherwise.replace(
        "volumes:\n  traces:", AGENT.format(name=its.name)[1:] + "volumes:\n  traces:"
    )
    for name in ("data", "agent"):
        its._otherwise += f"  {name}: {{name: {its.name}-{name}}}\n"
    try:
        assert docker("tag", build("agent"), f"{its.name}-agent:test").returncode == 0
        its.start(build("app"), build("mlflow"))
        its.compose("up", "--detach", "--no-deps", "agent", "open")
        its.compose("run", "--rm", "--no-deps", "-T", "bot", "python", "-c", SENDS)
        yield its
    finally:
        its.compose("down", "--volumes")
        docker("rmi", *(f"{its.name}{each}:test" for each in ("", "-agent", "-mlflow")))  # Not the one of the proxy.


def _addresses(container: str) -> list[str]:
    its = json.loads(docker("inspect", "-f", "{{json .NetworkSettings.Networks}}", container).stdout)
    return [f"{address}:5000" for each in its.values() for address in (each["IPAddress"], each["Gateway"]) if address]


def test_the_shell_of_the_agent_opens_the_page_under_no_name_and_no_address(made_up: MadeUp) -> None:
    hosts = [
        *(f"{name}:{PORT}" for name in ("host.docker.internal", "gateway.docker.internal", "192.168.65.254")),
        *(f"{each.split(':')[0]}:{PORT}" for each in _addresses(f"{made_up.name}-agent")),
        *("mlflow:5000", "trace-page:5000"),
        *_addresses(f"{made_up.name}-mlflow"),
        *_addresses(f"{made_up.name}-trace-page"),
    ]

    def tries(container: str) -> dict[str, int]:
        done = docker("exec", f"{made_up.name}-{container}", "python", "-c", TRIES, *hosts)
        assert done.returncode == 0, done.stderr[-2000:]
        found: dict[str, int] = json.loads(done.stdout)
        return found

    without = tries("open")
    assert without["trace-page:5000"] == 200
    if sys.platform == "darwin":  # Docker Desktop leads there from an ordinary network.
        assert without[f"host.docker.internal:{PORT}"] == 200
    assert set(tries("agent").values()) == {0}


def test_the_owner_opens_it_and_sees_a_step_within_a_step(made_up: MadeUp) -> None:
    def ask(path: str, body: Any = None) -> Any:
        data = json.dumps(body).encode() if body else None
        with urlopen(Request(made_up.page + path, data, {"Content-Type": "application/json"}), timeout=20) as answer:
            return json.loads(answer.read())

    where = [{"type": "MLFLOW_EXPERIMENT", "mlflow_experiment": {"experiment_id": "1"}}]
    [info] = ask("/api/3.0/mlflow/traces/search", {"locations": where})["traces"]
    [whole] = ask(f"/api/3.0/mlflow/traces/batchGet?trace_ids={info['trace_id']}")["traces"]
    spans = {each["name"]: each for each in whole["spans"]}
    assert SECRET in json.dumps(whole)
    assert spans["Read"]["parent_span_id"] == spans["Agent"]["span_id"]
    assert spans["Agent"]["parent_span_id"] == spans["conversation"]["span_id"]
