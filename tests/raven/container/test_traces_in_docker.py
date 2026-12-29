"""The real MLflow in its container, with made-up runs of the whole app: what only the real one can show."""

import json
import socket
import subprocess
import sys
from collections.abc import Iterator
from http.client import HTTPConnection
from typing import Any
from uuid import uuid4

import pytest

from tests.conftest import Build
from tests.raven.container.made_up_trace import MadeUp
from tests.raven.container.run import docker

PORT = 5353
REACHES = """
import socket, sys
for host, port in [each.split(":") for each in sys.argv[1:]]:
    try:
        socket.create_connection((host, int(port)), 5).close()
        print("open")
    except OSError:
        print("closed")
"""


@pytest.fixture(scope="module")
def made_up(build: Build) -> Iterator[MadeUp]:
    its = MadeUp(f"raven-test-{uuid4().hex[:8]}", PORT)
    try:
        its.start(build("import"), build("mlflow"))
        yield its
    finally:
        its.stop()


@pytest.fixture(scope="module")
def report(made_up: MadeUp) -> dict[str, Any]:
    return made_up.make_trace()


def field(line: str, name: str) -> str:
    """What a line of the log says."""
    return line.split(f"{name}=")[1].split()[0]


def found(having: str, experiment: str = "1") -> list[dict[str, Any]]:
    where = [{"type": "MLFLOW_EXPERIMENT", "mlflow_experiment": {"experiment_id": experiment}}]
    infos: list[dict[str, Any]] = ask(
        "POST", "/api/3.0/mlflow/traces/search", {"locations": where, "filter": having}
    ).get("traces", [])
    return infos


@pytest.fixture(scope="module")
def trace(made_up: MadeUp, report: dict[str, Any]) -> dict[str, Any]:
    """The one of the first run, as the page gets it."""
    [line] = report["finished"]
    [info] = found(f"tags.run = '{field(line, 'run')}'")
    [whole] = ask("GET", f"/api/3.0/mlflow/traces/batchGet?trace_ids={info['trace_id']}")["traces"]
    assert isinstance(whole, dict)
    return whole


def ask(method: str, path: str, body: Any = None, host: str = f"localhost:{PORT}") -> Any:
    page = HTTPConnection("127.0.0.1", PORT, timeout=20)
    page.request(method, path, json.dumps(body) if body else None, {"Host": host, "Content-Type": "application/json"})
    answer = page.getresponse()
    text = answer.read()
    return json.loads(text) if answer.status == 200 else answer.status


def test_the_whole_run_arrives(trace: dict[str, Any], report: dict[str, Any]) -> None:
    info = trace["trace_info"]
    [line] = report["finished"]
    assert f"run={info['tags']['run']} chat={info['tags']['chats']} " in line  # So a line of the log leads here.
    cost = json.loads(info["trace_metadata"]["mlflow.trace.cost"])["total_cost"]
    assert cost > 0 and f"cost={round(cost, 4)}" in line
    tokens = json.loads(info["trace_metadata"]["mlflow.trace.tokenUsage"])
    assert (tokens["input_tokens"], tokens["output_tokens"]) == (2000, 20)
    assert info["request_preview"] == "Hey! Are we still on for climbing on Friday?"
    assert info["trace_metadata"]["mlflow.trace.session"] and info["state"] == "OK"
    spans = trace["spans"]
    assert [each["name"] for each in spans] == ["reply", "Claude", "Claude", "mcp__raven__card"]
    text = json.dumps(spans)
    for part in ("leaves the time open", "asked Theo along twice", "Friday sounds great!", "private assistant of Theo"):
        assert part in text  # What Claude said, the memory, the card and the instructions.
    times = [(int(each["start_time_unix_nano"]), int(each["end_time_unix_nano"])) for each in spans]
    assert all(times[0][0] <= began <= ended <= times[0][1] for began, ended in times)


def test_what_became_of_the_draft_is_feedback_on_its_trace(trace: dict[str, Any]) -> None:
    [feedback] = trace["trace_info"]["assessments"]
    assert (feedback["assessment_name"], feedback["feedback"]["value"]) == ("draft", "sent")
    assert feedback["rationale"] == "The owner tapped Send." and feedback["source"]["source_type"] == "HUMAN"


def test_a_run_that_failed_is_there_too(report: dict[str, Any], trace: dict[str, Any]) -> None:
    line = report["failed"][0]
    [info] = found(f"tags.run = '{field(line, 'run')}'")
    assert info["state"] == "ERROR" and info["tags"]["failed"] == field(line, "why") == "declined"
    assert info["request_preview"] == "And bring your shoes"


def test_a_run_whose_answer_the_app_refused_can_be_found_in_the_same_way(
    report: dict[str, Any], trace: dict[str, Any]
) -> None:
    [line] = report["refused"]
    [info] = found("tags.failed = 'unusable'")
    assert info["tags"]["run"] == field(line, "run") and field(line, "why") == "unusable"
    assert info["state"] == "OK"  # Claude did answer. MLflow can't change that later.
    assert len(found("tags.failed LIKE '%'")) == len(report["failed"]) + 1  # And not the draft that went out.


def test_the_traces_of_a_chat_can_be_found(report: dict[str, Any], trace: dict[str, Any]) -> None:
    code = field(report["finished"][0], "chat")
    assert len(found(f"tags.chats LIKE '%{code}%'")) == 1 + len(report["failed"]) + len(report["refused"])
    [line] = report["asked"]
    [info] = found(f"tags.run = '{field(line, 'run')}'")
    assert info["request_preview"] == "Where can we climb?" and code not in str(info["tags"])
    assert found("tags.chats LIKE '%000000%'") == [] == found("tags.chats = 'all'")


def test_the_content_of_an_attachment_is_nowhere_in_the_volume(
    made_up: MadeUp, report: dict[str, Any], trace: dict[str, Any]
) -> None:
    assert len(report["attached"]) == 2 and all(report["attached"].values())  # Claude did get both.
    looks = """import pathlib, sys
all_of_it = b"".join(each.read_bytes() for each in pathlib.Path("/traces").rglob("*") if each.is_file())
print([each.encode() in all_of_it for each in sys.argv[1:]])"""
    words = [*report["attached"], "Are we still on for climbing"]  # The last one shows that the search finds something.
    done = docker("exec", f"{made_up.name}-mlflow", "python", "-c", looks, *words)
    assert done.stdout.strip() == "[False, False, True]", done.stderr


def test_the_app_sees_that_mlflow_answers(report: dict[str, Any]) -> None:
    assert report["answers"] is True


def test_made_up_traces_can_be_copied_to_another_mlflow(made_up: MadeUp, trace: dict[str, Any]) -> None:
    """Here, the other one is the same MLflow. In a process of its own, because MLflow keeps its address for all."""
    copy = f"""from tests.raven.container.made_up_trace import MadeUp
print(MadeUp({made_up.name!r}, {PORT}).copy({made_up.page!r}, "Elsewhere"))"""
    done = subprocess.run([sys.executable, "-c", copy], capture_output=True, text=True, check=False, timeout=120)
    there = ask("GET", "/api/2.0/mlflow/experiments/get-by-name?experiment_name=Elsewhere")["experiment"]
    copies = found("", there["experiment_id"])
    assert done.stdout.strip() == str(len(copies)) == str(len(found(""))), done.stderr
    [info] = [each for each in copies if each["tags"]["run"] == trace["trace_info"]["tags"]["run"]]
    [whole] = ask("GET", f"/api/3.0/mlflow/traces/batchGet?trace_ids={info['trace_id']}")["traces"]
    assert [each["name"] for each in whole["spans"]] == [each["name"] for each in trace["spans"]]
    assert "Friday sounds great!" in json.dumps(whole["spans"])


def test_only_this_computer_can_open_the_page(made_up: MadeUp) -> None:
    for name, open_at in (("mlflow", None), ("trace-page", [{"HostIp": "127.0.0.1", "HostPort": str(PORT)}])):
        [there] = json.loads(docker("inspect", f"{made_up.name}-{name}").stdout)
        assert there["NetworkSettings"]["Ports"].get("5000/tcp") == open_at
    with socket.create_connection(("127.0.0.1", PORT), 5):
        pass
    for address in own_addresses():  # As another device in the network would call it.
        with pytest.raises(OSError), socket.create_connection((address, PORT), 5):
            pass


def test_another_container_cannot_open_the_page_through_the_address_of_this_computer(
    made_up: MadeUp, image: str
) -> None:
    calls = [f"{address}:{PORT}" for address in own_addresses()]
    done = docker("run", "--rm", "--name", f"{made_up.name}-other", image, "python", "-c", REACHES, *calls)
    assert done.stdout.split() == ["closed"] * len(calls), done.stderr


def own_addresses() -> list[str]:
    """Those of this computer in its networks."""
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as there:
        try:
            there.connect(("192.0.2.1", 9))  # It sends nothing, and only chooses the way out.
        except OSError:
            pytest.skip("this computer is in no network")
        return [there.getsockname()[0]]


@pytest.mark.parametrize("host", ["evil.test", f"evil.test:{PORT}", "host.docker.internal"])
def test_a_web_site_cannot_read_the_page_through_a_name_of_its_own(made_up: MadeUp, host: str) -> None:
    """DNS rebinding: a site in the browser of the owner lets its name lead to 127.0.0.1."""
    assert ask("GET", "/api/2.0/mlflow/experiments/get?experiment_id=0", host=host) == 404
    assert ask("GET", "/api/2.0/mlflow/experiments/get?experiment_id=0")["experiment"]


def test_mlflow_reaches_nothing_outside(made_up: MadeUp) -> None:
    """Whatever is in it, no trace can leave."""
    mlflow = ("exec", f"{made_up.name}-mlflow", "python", "-c", REACHES)
    assert docker(*mlflow, "127.0.0.1:5000", "1.1.1.1:443", "pypi.org:443").stdout.split() == [
        *("open", "closed", "closed")
    ]


def test_mlflow_has_no_rights_and_stays_small(made_up: MadeUp, trace: dict[str, Any]) -> None:
    [there] = json.loads(docker("inspect", f"{made_up.name}-mlflow").stdout)
    assert there["HostConfig"]["Memory"] == 700 * 1024**2 and there["State"]["Running"]
    programs = docker("top", f"{made_up.name}-mlflow", "-o", "pid,args").stdout.splitlines()[1:]
    assert 0 < len(programs) < 6, programs  # The job processes would be eight more.
