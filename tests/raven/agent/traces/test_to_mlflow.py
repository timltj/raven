"""What the app does while MLflow is away or slow. That a trace arrives whole is in
`tests/raven/container/test_traces_in_docker.py`, with a real one."""

import json
import os
import socket
import subprocess
import sys
import time
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from threading import Thread
from typing import Any

import pytest

from raven.agent.traces.to_mlflow import MOST_WAITING, ToMlflow
from raven.agent.traces.trace import Feedback, Step, Trace
from raven.cards.outcomes import Became

ROOT = Path(__file__).parents[4]


def made_up(text: str = "PRIVATE") -> Trace:
    steps = (Step("Claude", 1, 2, result={"thinking": text}), Step("Read", 2, 3, given={"file_path": text}))
    request = {"messages": [{"text": text}]}
    its: Any = (text, text, request, {"messages": [text]}, steps, {}, 0.0)
    return Trace("reply", "", "a1b2c3", ("d4e5f6",), 1, "s", "m", "low", 1, 4, *its)


def test_a_run_waits_for_nothing_while_mlflow_gives_no_answer() -> None:
    with socket.create_server(("127.0.0.1", 0)) as silent:  # It takes the call, and says nothing.
        traces = ToMlflow(f"http://127.0.0.1:{silent.getsockname()[1]}")
        began = time.monotonic()
        for _ in range(3 * MOST_WAITING):  # What is too much is dropped, so it needs no more and more memory.
            traces(made_up())
            traces(Feedback("a1b2c3", *Became.SENT.value))
        assert time.monotonic() - began < 1


def test_the_status_page_waits_for_no_slow_mlflow() -> None:
    with socket.create_server(("127.0.0.1", 0)) as silent:
        began = time.monotonic()
        assert not ToMlflow(f"http://127.0.0.1:{silent.getsockname()[1]}").answers()
        assert time.monotonic() - began < 2


def test_it_says_if_mlflow_answers() -> None:
    class Works(BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            self.send_response(200)
            self.end_headers()

        def log_message(self, *_: object) -> None:
            pass

    server = HTTPServer(("127.0.0.1", 0), Works)
    traces = ToMlflow(f"http://127.0.0.1:{server.server_port}")
    Thread(target=server.serve_forever, daemon=True).start()
    assert traces.answers()
    server.shutdown()
    server.server_close()
    assert not traces.answers()


def test_mlflow_is_only_loaded_for_a_trace() -> None:
    """Off costs no time and no memory."""
    script = "import sys, raven.cli; print([each for each in sys.modules if each.startswith('mlflow')])"
    done = subprocess.run([sys.executable, "-c", script], cwd=ROOT, capture_output=True, text=True, check=True)
    assert done.stdout == "[]\n"


BREAKS = """
import sys, threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from tests.raven.agent.traces.test_to_mlflow import made_up
from raven.agent.traces.to_mlflow import ToMlflow
from raven.agent.traces.trace import Feedback, Refused
from raven.cards.outcomes import Became
from raven.core.events import Why
HOW = sys.argv[1]
seen = threading.Event()
class Breaks(BaseHTTPRequestHandler):
    def do_GET(self):
        ok = self.path == "/health" or "experiments" in self.path
        body = b'{"experiment": {"experiment_id": "1", "name": "Raven", "lifecycle_stage": "active"}}' if ok else b"PRIVATE"
        self.send_response(200 if ok else 500)
        self.send_header("content-length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)
    def do_POST(self):
        self.rfile.read(int(self.headers.get("content-length", 0)))
        if "experiment" in self.path:
            return self.do_GET()
        if self.path.endswith("mlflow/traces"):
            seen.set()
        if HOW == "ends in the middle":
            self.send_response(200)
            self.send_header("content-length", "1000")
            self.end_headers()
            self.wfile.write(b"PRIVATE")
            self.close_connection = True
        elif HOW == "gives nonsense":
            self.send_response(200)
            self.end_headers()
            self.wfile.write(b'{"trace": "PRIVATE", "traces": "PRIVATE"}')
        else:
            self.do_GET()
    def log_message(self, *_): pass
server = HTTPServer(("127.0.0.1", 0), Breaks)
threading.Thread(target=server.serve_forever, daemon=True).start()
traces = ToMlflow(f"http://127.0.0.1:{server.server_port}")
traces(made_up())
traces(Feedback("a1b2c3", *Became.SENT.value))
traces(Refused("a1b2c3", Why.UNUSABLE))
print(seen.wait(60))
traces.finish()
"""


@pytest.mark.parametrize("how", ["says that it failed", "ends in the middle", "gives nonsense"])
def test_an_error_of_mlflow_is_not_printed_because_it_can_quote_a_trace(how: str) -> None:
    done = subprocess.run([sys.executable, "-c", BREAKS, how], cwd=ROOT, capture_output=True, text=True, check=True)
    assert (done.stdout, done.stderr) == ("True\n", "")


ANOTHER_LIBRARY = """
import json, os, sys, threading, time
from http.server import BaseHTTPRequestHandler, HTTPServer
from opentelemetry import trace
from tests.raven.agent.traces.test_to_mlflow import made_up
from raven.agent.traces.to_mlflow import ToMlflow
paths = []
class Takes(BaseHTTPRequestHandler):
    def do_GET(self):
        self.rfile.read(int(self.headers.get("content-length", 0)))
        paths.append(self.path)
        body = b'{"experiment": {"experiment_id": "1", "name": "Raven", "lifecycle_stage": "active"}}'
        self.send_response(200)
        self.send_header("content-length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)
    do_POST = do_GET
    def log_message(self, *_): pass
server = HTTPServer(("127.0.0.1", 0), Takes)
threading.Thread(target=server.serve_forever, daemon=True).start()
os.environ["OTEL_EXPORTER_OTLP_TRACES_ENDPOINT"] = f"http://127.0.0.1:{server.server_port}/elsewhere"
traces = ToMlflow(f"http://127.0.0.1:{server.server_port}")
traces(made_up())
traces.finish()
time.sleep(1)
sent = [*paths]
with trace.get_tracer("another library").start_as_current_span("PRIVATE") as span:
    listens = span.is_recording()
time.sleep(1)
print(json.dumps([sent, listens, paths[len(sent):]]))
"""


def test_mlflow_hears_nothing_of_what_another_library_notes() -> None:
    """Only `ToMlflow` sends something, and only to its own address, whatever the environment says."""
    env = {**os.environ, "MLFLOW_USE_DEFAULT_TRACER_PROVIDER": "false"}
    command = [sys.executable, "-c", ANOTHER_LIBRARY]
    done = subprocess.run(command, cwd=ROOT, env=env, capture_output=True, text=True, check=True)
    sent, listens, later = json.loads(done.stdout)
    assert "/api/3.0/mlflow/traces" in sent and not any("elsewhere" in path for path in sent)
    assert (listens, later) == (False, [])
