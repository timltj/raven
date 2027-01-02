"""The real MLflow and its page in their containers, with made-up runs of the whole app: a trace arrives, only the owner's computer
can open the page, and what is deleted is nowhere in the volume any more."""

import json
import re
import socket
import sys
import time
from collections.abc import Iterator
from http.client import HTTPConnection
from typing import Any
from uuid import uuid4

import pytest

from tests.conftest import Build
from tests.raven.container.inside_forgotten import DELETED, EDITED, NEW, OLD, STAYS
from tests.raven.container.run import docker
from tests.raven.container.sample_trace import MadeUp
from tests.raven.container.trace_numbers import read, table

PORT = 5353
AGENT = """  agent:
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
TRIES = """
import json, sys, urllib.request, urllib.error
from concurrent.futures import ThreadPoolExecutor
def tries(host):
    asks = urllib.request.Request(f"http://{host}/health", headers={"Host": "localhost:5000"})
    try:
        return urllib.request.urlopen(asks, timeout=5).status
    except urllib.error.HTTPError as error:
        return error.code
    except OSError:
        return 0
with ThreadPoolExecutor(32) as each:
    print(json.dumps(dict(zip(sys.argv[1:], each.map(tries, sys.argv[1:])))))
"""
LOOKS = """
import json, pathlib, sys
all_of_it = b"\\n".join(each.read_bytes() for each in pathlib.Path("/traces").rglob("*") if each.is_file())
print(json.dumps([all_of_it.count(bytes.fromhex(each)) for each in sys.argv[1:]]))
"""
# Copies of deleted rows can be left, but only by chance. So this looks at the free pages, which are always there after a deletion
# until the database is packed.
FREE = "import sqlite3; print(sqlite3.connect('/traces/mlflow.db').execute('PRAGMA freelist_count').fetchone()[0])"


@pytest.fixture(scope="module")
def made_up(build: Build) -> Iterator[MadeUp]:
    its = MadeUp(f"raven-test-{uuid4().hex[:8]}", PORT)
    its._otherwise = its._otherwise.replace("volumes:\n  traces:", AGENT.format(name=its.name) + "volumes:\n  traces:")
    for name in ("data", "agent"):
        its._otherwise += f"  {name}: {{name: {its.name}-{name}}}\n"
    try:
        assert docker("tag", build("agent"), f"{its.name}-agent:test").returncode == 0
        its.start(build("import"), build("mlflow"))
        yield its
    finally:
        its.stop()
        docker("rmi", f"{its.name}-agent:test")


def ask(method: str, path: str, body: Any = None, host: str = f"localhost:{PORT}") -> Any:
    page = HTTPConnection("127.0.0.1", PORT, timeout=20)
    page.request(method, path, json.dumps(body) if body else None, {"Host": host, "Content-Type": "application/json"})
    answer = page.getresponse()
    text = answer.read()
    return json.loads(text) if answer.status == 200 else answer.status


def test_the_whole_run_arrives_with_what_became_of_its_draft(made_up: MadeUp) -> None:
    [line] = made_up.make_trace()["finished"]
    where = [{"type": "MLFLOW_EXPERIMENT", "mlflow_experiment": {"experiment_id": "1"}}]
    having = f"tags.run = '{line.split('run=')[1].split()[0]}'"  # So a line of the log leads here.
    [info] = ask("POST", "/api/3.0/mlflow/traces/search", {"locations": where, "filter": having})["traces"]
    [whole] = ask("GET", f"/api/3.0/mlflow/traces/batchGet?trace_ids={info['trace_id']}")["traces"]
    about = info["trace_metadata"]
    assert f"chat={info['tags']['chats']} " in line and info["state"] == "OK"
    cost = json.loads(about["mlflow.trace.cost"])["total_cost"]
    assert cost > 0 and f"cost={round(cost, 4)}" in line
    tokens = json.loads(about["mlflow.trace.tokenUsage"])
    assert (tokens["input_tokens"], tokens["output_tokens"]) == (2000, 20)
    assert info["request_preview"] == "Hey! Are we still on for climbing on Friday?"
    spans = whole["spans"]
    assert [each["name"] for each in spans] == ["reply", "Claude", "Claude", "mcp__raven__card"]
    assert {each["parent_span_id"] for each in spans[1:]} == {spans[0]["span_id"]}
    text = json.dumps(spans)
    for part in ("leaves the time open", "asked Theo along twice", "Friday sounds great!", "private assistant of Theo"):
        assert part in text  # What Claude said, the memory, the card and the instructions.
    [feedback] = whole["trace_info"]["assessments"]
    assert (feedback["assessment_name"], feedback["feedback"]["value"]) == ("draft", "sent")


def test_the_numbers_of_the_runs_come_without_a_word_or_a_code_of_a_chat(made_up: MadeUp) -> None:
    made_up.make_trace()
    runs = list(read(made_up.page))
    assert {each.kind for each in runs} == {"reply", "conversation"}
    assert all(each.dollars > 0 and each.seconds > 0 for each in runs)
    assert {each.given for each in runs if each.kind == "reply"} == {2000}  # Each of the two that failed got 1000.
    words = {each for each in table(runs).split() if not re.fullmatch(r"\d{1,3}(\.\d+)?%?", each)}  # A code is longer.
    assert words == {"kind", "runs", "dollars", "seconds", "cached", "reply", "conversation"}


def test_only_this_computer_can_open_the_page_and_no_web_site_through_a_name_of_its_own(made_up: MadeUp) -> None:
    path = "/api/2.0/mlflow/experiments/get?experiment_id=0"
    assert ask("GET", path)["experiment"]
    assert ask("GET", path, host=f"evil.test:{PORT}") == 404  # DNS rebinding: its name leads to 127.0.0.1.
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as there:
        try:
            there.connect(("192.0.2.1", 9))  # It sends nothing, and only chooses the way out.
        except OSError:
            return  # This computer is in no network.
        its = there.getsockname()[0]
    with (
        pytest.raises(OSError),
        socket.create_connection((its, PORT), 5),
    ):  # As another device in the network would call it.
        pass


def test_the_shell_of_the_agent_opens_the_page_under_no_name_and_no_address(made_up: MadeUp) -> None:
    """That the proxy leads there neither is in `test_proxy_in_docker.py`."""
    made_up.compose("up", "--detach", "--no-deps", "agent", "open")

    def addresses(name: str) -> list[str]:
        shown = docker("inspect", "-f", "{{json .NetworkSettings.Networks}}", f"{made_up.name}-{name}").stdout
        its = json.loads(shown).values()
        return [address for each in its for address in (each["IPAddress"], each["Gateway"]) if address]

    computer = ["host.docker.internal", "gateway.docker.internal", "192.168.65.254", *addresses("agent")]
    inside = ["mlflow", "trace-page", *addresses("mlflow"), *addresses("trace-page")]
    hosts = [*(f"{each}:{PORT}" for each in computer), *(f"{each}:5000" for each in inside)]

    def tries(container: str) -> dict[str, int]:
        done = docker("exec", f"{made_up.name}-{container}", "python", "-c", TRIES, *hosts)
        assert done.returncode == 0, done.stderr[-2000:]
        found: dict[str, int] = json.loads(done.stdout)
        return found

    without = tries("open")
    assert without["trace-page:5000"] == 200
    if sys.platform == "darwin":  # Docker Desktop leads there from an ordinary network.
        assert without[f"host.docker.internal:{PORT}"] == 200
    assert {*tries("agent").values()} == {0}


def _forms(text: str) -> list[bytes]:
    """As it is, in JSON, and in JSON inside JSON. Each time with "Ö" itself and with its number."""
    found = {text.encode()}
    for ascii_only in (True, False):
        once = json.dumps(text, ensure_ascii=ascii_only)[1:-1]
        twice = json.dumps(once, ensure_ascii=ascii_only)[1:-1]
        found |= {once.encode(), twice.encode()}
    return [*sorted(found), text.split()[0].encode(), text.split()[0].encode("utf-16-le")]


def test_what_is_deleted_or_too_old_is_nowhere_in_the_volume(made_up: MadeUp) -> None:
    """Not in the database, not in what is left free there, and in no other file. This looks at every byte."""
    mlflow = f"{made_up.name}-mlflow"

    def count(text: str) -> int:
        done = docker("exec", mlflow, "python", "-c", LOOKS, *(each.hex() for each in _forms(text)))
        assert done.returncode == 0, done.stderr
        return sum(json.loads(done.stdout))

    def loses(*texts: str) -> bool:
        """It packs the database some seconds after the deletion."""
        end = time.monotonic() + 60
        while any(map(count, texts)) or docker("exec", mlflow, "python", "-c", FREE).stdout.strip() != "0":
            if time.monotonic() > end:
                return False
            time.sleep(1)
        return True

    with made_up.open("tests.raven.container.inside_forgotten") as app:
        assert app.stdin and app.stdout and app.stderr
        assert app.stdout.readline() == "all is there\n", app.stderr.read()[-3000:]
        for text in (DELETED, EDITED, STAYS, OLD, NEW):
            assert count(text), text  # So the search finds what is there.
        app.stdin.write("\n")
        app.stdin.flush()
        assert app.stdout.readline() == "deleted\n", app.stderr.read()[-3000:]
    assert loses(DELETED, EDITED) and count(STAYS)
    made_up.compose("restart", "mlflow")  # It looks for traces of more than 30 days when it starts, and then each hour.
    made_up.wait()
    assert loses(OLD) and count(NEW) and count(STAYS)
