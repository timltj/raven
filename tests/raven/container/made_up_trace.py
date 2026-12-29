"""Shows one made-up trace in the real MLflow, beside a Raven that already runs, and touches nothing of it.

    uv run python -m tests.raven.container.made_up_trace        # start
    uv run python -m tests.raven.container.made_up_trace stop   # and delete all of it
    uv run python -m tests.raven.container.made_up_trace copy <address> <experiment>   # to another MLflow

A made-up person writes, and a made-up Claude answers. Everything between them is real: the bot, the agent, and the MLflow of
`container/compose.yaml`. It costs nothing, and nothing goes to Telegram or Anthropic.
"""

import json
import os
import subprocess
import sys
import tempfile
import time
import warnings
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any
from urllib.request import urlopen

from raven.agent.traces.to_mlflow import EXPERIMENT

ROOT = Path(__file__).parents[3]
NAME, PORT = "raven-made-up", 5252
# Other names, another port, and no file of the owner. All else stays as in `compose.yaml`.
OTHERWISE = """
name: {name}
services:
  bot:
    build: {{target: import}}
    image: {name}:test  # The one of the import, because only that has the bot and the agent.
    container_name: {name}
    entrypoint: []
    volumes: !override ["{root}/tests:/made-up/tests:ro"]
    environment: {{PYTHONPATH: "/app/src:/made-up"}}
    tmpfs: !override ["/tmp:mode=1777", "/app/data:mode=1777"]
  mlflow:
    image: {name}-mlflow:test
    container_name: {name}-mlflow
  trace-page:
    container_name: {name}-trace-page
    ports: !override ["127.0.0.1:{port}:5000"]
volumes:
  traces: {{name: {name}-traces}}
"""


class MadeUp:
    """Its own containers, images and volume."""

    def __init__(self, name: str = NAME, port: int = PORT) -> None:
        self.name, self.page = name, f"http://127.0.0.1:{port}"
        self._otherwise = OTHERWISE.format(name=name, port=port, root=ROOT)

    @contextmanager
    def _command(self, *arguments: str) -> Iterator[list[str]]:
        with tempfile.NamedTemporaryFile("w", suffix=".yaml") as more:
            more.write(self._otherwise)
            more.flush()
            files = ("-f", str(ROOT / "container/compose.yaml"), "-f", more.name)
            yield ["docker", "compose", "-p", self.name, "--profile", "traces", *files, *arguments]

    def compose(self, *arguments: str) -> str:
        with self._command(*arguments) as command:
            done = subprocess.run(command, capture_output=True, text=True, check=False, timeout=900)
        if done.returncode:
            raise RuntimeError(done.stderr[-3000:])
        return done.stdout

    def start(self, app: str = "", mlflow: str = "") -> None:
        """With these images, or with new ones. They get names of its own, and only those go at the end."""
        if app and mlflow:
            for image, name in ((app, self.name), (mlflow, f"{self.name}-mlflow")):
                subprocess.run(["docker", "tag", image, f"{name}:test"], check=True, capture_output=True, timeout=60)
        else:
            self.compose("build", "bot", "mlflow")
        self.compose("up", "--detach", "mlflow", "trace-page")
        self.wait()

    def wait(self) -> None:
        """Until MLflow answers."""
        for _ in range(120):
            try:
                with urlopen(f"{self.page}/health", timeout=2):
                    return
            except OSError:
                time.sleep(1)
        raise RuntimeError("MLflow gives no answer")

    @contextmanager
    def open(self, module: str) -> Iterator[subprocess.Popen[str]]:
        """A program in the container of the bot, with its input and output."""
        run = ("run", "--rm", "--no-deps", "-T", "bot", "python", "-m", module)
        pipes: Any = {"stdin": subprocess.PIPE, "stdout": subprocess.PIPE, "stderr": subprocess.PIPE}
        with self._command(*run) as command, subprocess.Popen(command, text=True, **pipes) as app:
            try:
                yield app
            finally:
                app.kill()

    def make_trace(self) -> dict[str, Any]:
        """Returns what the log said about the run, and what the owner saw."""
        run = ("run", "--rm", "--no-deps", "-T", "bot", "python", "-m", "tests.raven.container.inside_trace")
        report: dict[str, Any] = json.loads(self.compose(*run))
        return report

    def copy(self, address: str, experiment: str) -> int:
        """Copies its traces, without the feedback, to another MLflow, and says how many. Never the ones of a real chat: it
        reads only its own page."""
        os.environ |= {"MLFLOW_DISABLE_TELEMETRY": "true", "DO_NOT_TRACK": "true", "MLFLOW_DISABLE_AGENT_HINT": "1"}
        import mlflow
        from mlflow.tracing.utils.copy import copy_trace_to_experiment

        warnings.filterwarnings("ignore", module="google.protobuf")
        mlflow.set_tracking_uri(self.page)
        made_up = mlflow.get_experiment_by_name(EXPERIMENT)
        assert made_up
        traces: Any = mlflow.search_traces(locations=[made_up.experiment_id], return_type="list")
        mlflow.set_tracking_uri(address)
        to = mlflow.set_experiment(experiment).experiment_id
        for each in traces:
            copy_trace_to_experiment(each.to_dict(), to)
        mlflow.flush_trace_async_logging()
        return len(traces)

    def stop(self) -> None:
        self.compose("down", "--volumes")
        own = [f"{self.name}:test", f"{self.name}-mlflow:test"]  # Not the one of the page, which others use too.
        subprocess.run(["docker", "rmi", *own], check=False, capture_output=True, timeout=60)


def main() -> None:
    made_up = MadeUp()
    if sys.argv[1:] == ["stop"]:
        made_up.stop()
        print("All of it is gone.")
        return
    if sys.argv[1:2] == ["copy"] and len(sys.argv) == 4:
        print(f"Copied {made_up.copy(*sys.argv[2:])} made-up traces.")
        return
    if sys.argv[1:]:
        sys.exit(__doc__)
    print("This takes a few minutes the first time.")
    made_up.start()
    report = made_up.make_trace()
    print(f"\nThe line in the log:\n{report['finished'][0]}\n\nThe trace: {made_up.page}/#/experiments/1/traces")
    print("To delete all of it: uv run python -m tests.raven.container.made_up_trace stop")


if __name__ == "__main__":
    main()
