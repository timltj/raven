"""Starts MLflow in its container, and sees to it that what is deleted there is really gone. See `container/compose.yaml`.

The API of MLflow only marks the place of a deleted trace as free, and SQLite can leave a copy of a row that it had moved
before (seen with 3.46.1 on 28 Dec 2026, although it overwrites what it deletes). So this packs the database after each
deletion, whoever deleted something: the app, the owner on the page, or this program itself, which deletes every trace
after 30 days.

The database itself notes that something was deleted, in the same step. So a stop in between loses nothing.

It runs in the image of MLflow, which has nothing of the app. So it uses only Python itself.
"""

import json
import signal
import sqlite3
import subprocess
import sys
import time
from contextlib import closing, suppress
from pathlib import Path
from urllib.request import Request, urlopen

DATABASE = Path("/traces/mlflow.db")
SERVER = "http://127.0.0.1:5000/api/2.0/mlflow"
DAYS = 30
LOOKS_EVERY = 5  # Seconds.
DELETES_EVERY = 3600
# A table and a trigger beside those of MLflow. They have no text. If an update of MLflow makes its own table again, the
# trigger is gone, and comes back here.
NOTE = """
CREATE TABLE IF NOT EXISTS raven_deleted (number INTEGER PRIMARY KEY);
INSERT INTO raven_deleted SELECT NULL WHERE NOT EXISTS (SELECT 1 FROM sqlite_master WHERE name = 'raven_notes');
CREATE TRIGGER IF NOT EXISTS raven_notes AFTER DELETE ON trace_info
BEGIN INSERT INTO raven_deleted VALUES (NULL); END;
"""  # A number for each deleted trace. So one that is deleted while this packs is not taken for one before it.


def pack(database: Path = DATABASE) -> bool:
    """Write the database again without what was deleted. False if there was nothing to do."""
    if not database.exists():
        return False
    with closing(sqlite3.connect(database, timeout=20, isolation_level=None)) as there:
        if not there.execute("SELECT 1 FROM sqlite_master WHERE name = 'trace_info'").fetchone():
            return False  # MLflow hasn't made its tables yet.
        if not there.execute("SELECT 1 FROM sqlite_master WHERE name = 'raven_notes'").fetchone():
            there.executescript(NOTE)
        [last] = there.execute("SELECT max(number) FROM raven_deleted").fetchone()
        if last is None:
            return False
        there.execute("VACUUM")
        there.execute("DELETE FROM raven_deleted WHERE number <= ?", (last,))
        return True


def delete_old(now: float) -> None:
    """Every trace that began more than 30 days ago, also in an experiment that the owner deleted on the page."""
    before = int((now - DAYS * 24 * 3600) * 1000)
    found = _post("experiments/search", {"max_results": 1000, "view_type": "ALL"}).get("experiments", [])
    for each in found:
        _post("traces/delete-traces", {"experiment_id": each["experiment_id"], "max_timestamp_millis": before})


def _post(what: str, body: dict[str, object]) -> dict[str, list[dict[str, str]]]:
    request = Request(f"{SERVER}/{what}", json.dumps(body).encode(), {"Content-Type": "application/json"})
    with urlopen(request, timeout=30) as answer:
        found: dict[str, list[dict[str, str]]] = json.load(answer)
        return found


def main() -> int:
    server = subprocess.Popen(sys.argv[1:])
    for each in (signal.SIGTERM, signal.SIGINT):
        signal.signal(each, lambda *_: server.terminate())
    delete_at = 0.0
    while server.poll() is None:
        if time.monotonic() >= delete_at:
            with suppress(OSError, ValueError):  # It still starts, or is busy. Then again in a moment.
                delete_old(time.time())
                delete_at = time.monotonic() + DELETES_EVERY
        with suppress(sqlite3.Error):  # Somebody writes. The note stays, so it comes again.
            pack()
        with suppress(subprocess.TimeoutExpired):
            server.wait(LOOKS_EVERY)
    return server.returncode


if __name__ == "__main__":
    sys.exit(main())
