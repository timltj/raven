"""What is deleted is nowhere in the volume of the real MLflow any more: not in its database, not in what is left free there,
and in no other file. The test looks at every byte, and finds the same words before the deletion."""

import json
import time
from collections.abc import Callable, Iterator
from typing import Any
from urllib.request import Request, urlopen
from uuid import uuid4

import pytest

from tests.conftest import Build
from tests.raven.container.inside_forgotten import DELETED, EDITED, NEW, OLD, SECOND, STAYS, STICKER
from tests.raven.container.made_up_trace import MadeUp
from tests.raven.container.run import docker

PORT = 5555
LOOKS = """
import json, pathlib, sys
all_of_it = b"\\n".join(each.read_bytes() for each in pathlib.Path("/traces").rglob("*") if each.is_file())
print(json.dumps([all_of_it.count(bytes.fromhex(each)) for each in sys.argv[1:]]))
"""


def forms(text: str) -> list[bytes]:
    """As it is, in JSON, and in JSON inside JSON. Each time with "Ö" itself and with its number."""
    found = {text.encode()}
    for ascii_only in (True, False):
        once = json.dumps(text, ensure_ascii=ascii_only)[1:-1]
        twice = json.dumps(once, ensure_ascii=ascii_only)[1:-1]
        found |= {once.encode(), twice.encode()}
    return [*sorted(found), text.split()[0].encode(), text.split()[0].encode("utf-16-le")]


class Volume:
    def __init__(self, name: str) -> None:
        self.name = name

    def count(self, text: str) -> int:
        """In all files, read by a container of its own, so that it works while MLflow is off."""
        words = [each.hex() for each in forms(text)]
        mount = ("--mount", f"type=volume,src={self.name}-traces,dst=/traces,readonly")
        done = docker(
            *("run", "--rm", "--name", f"{self.name}-looks", "--network", "none", "--user", "0", *mount),
            *("--entrypoint", "python", f"{self.name}-mlflow:test", "-c", LOOKS, *words),
        )
        assert done.returncode == 0, done.stderr
        return sum(json.loads(done.stdout))

    def is_packed(self) -> bool:
        """Copies of deleted rows can be left, but only by chance. So this looks at the free pages, which are always there
        after a deletion until the database is packed."""
        look = (
            "import sqlite3; print(sqlite3.connect('/traces/mlflow.db').execute('PRAGMA freelist_count').fetchone()[0])"
        )
        return docker("exec", f"{self.name}-mlflow", "python", "-c", look).stdout.strip() == "0"

    def loses(self, *texts: str) -> bool:
        """It packs the database some seconds after the deletion."""
        end = time.monotonic() + 60
        while any(self.count(each) for each in texts) or not self.is_packed():
            if time.monotonic() > end:
                return False
            time.sleep(2)
        return True


def deletes_on_the_page(made_up: MadeUp, having: str) -> int:
    def ask(path: str, body: dict[str, Any]) -> Any:
        request = Request(f"{made_up.page}/api/{path}", json.dumps(body).encode(), {"Content-Type": "application/json"})
        with urlopen(request, timeout=20) as answer:
            return json.load(answer)

    where = [{"type": "MLFLOW_EXPERIMENT", "mlflow_experiment": {"experiment_id": "1"}}]
    found = ask("3.0/mlflow/traces/search", {"locations": where, "filter": having})["traces"]
    these = {"experiment_id": "1", "request_ids": [each["trace_id"] for each in found]}
    deleted: int = ask("3.0/mlflow/traces/delete-traces", these)["traces_deleted"]
    return deleted


@pytest.fixture(scope="module")
def made_up(build: Build) -> Iterator[MadeUp]:
    its = MadeUp(f"raven-test-17-{uuid4().hex[:8]}", PORT)
    try:
        its.start(build("import"), build("mlflow"))
        yield its
    finally:
        its.stop()


@pytest.fixture
def inside(made_up: MadeUp) -> Iterator[Callable[[str], None]]:
    """The app in its container. Call it with what it must say next, and it goes on after that."""
    with made_up.open("tests.raven.container.inside_forgotten") as app:
        assert app.stdin and app.stdout
        given, said = app.stdin, app.stdout
        is_first = [True]

        def goes_on_until(what: str) -> None:
            if not is_first[0]:
                given.write("\n")
                given.flush()
            is_first[0] = False
            assert said.readline().strip() == what, app.stderr.read()[-3000:] if app.stderr else ""

        yield goes_on_until
        app.kill()


def test_what_is_deleted_is_nowhere_in_the_volume(made_up: MadeUp, inside: Callable[[str], None]) -> None:
    volume = Volume(made_up.name)
    inside("all is there")
    for text in (DELETED, EDITED, STAYS, NEW, OLD):
        assert volume.count(text), text  # So the search finds what is there.
    inside("deleted")
    assert volume.loses(DELETED, EDITED)
    assert volume.count(STAYS) and volume.count(SECOND)

    made_up.compose("stop", "mlflow")
    inside("deleted while it is off")
    assert volume.count(SECOND)
    made_up.compose("start", "mlflow")
    made_up.wait()
    inside("a new trace")
    assert volume.loses(SECOND)
    assert volume.count(f"{STAYS} at the end")

    assert volume.loses(OLD)  # More than 30 days old. MLflow looks for those when it starts, and then each hour.
    assert volume.count(NEW)  # 29 days.
    assert deletes_on_the_page(made_up, "tags.chats = 'ffffff'") == 1  # The owner can do it too.
    assert volume.loses(NEW)

    inside("a sticker")
    assert volume.count(STICKER)
    inside("no sticker")
    assert volume.loses(STICKER, STAYS)  # What is on a sticker is in the trace of every draft, so all go.
