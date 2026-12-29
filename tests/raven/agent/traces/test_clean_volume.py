"""The program that starts MLflow packs the database after each deletion, so that the deleted bytes are gone. With a small
database here. With the one of the real MLflow, it is in `tests/raven/container/test_forgotten_in_docker.py`."""

import sqlite3
from collections.abc import Callable
from contextlib import closing
from pathlib import Path

import pytest

from raven.agent.traces import clean_volume


@pytest.fixture
def database(tmp_path: Path) -> Path:
    path = tmp_path / "mlflow.db"
    run(path, "CREATE TABLE trace_info (id INTEGER PRIMARY KEY, text TEXT)")
    clean_volume.pack(path)  # It makes its trigger, as at the start.
    run(path, *(f"INSERT INTO trace_info VALUES ({at}, 'ZEBRA {'x' * 500}')" for at in range(50)))
    return path


def run(path: Path, *commands: str) -> None:
    """Deleted bytes stay in the file, so that it needs no luck to see them."""
    with closing(sqlite3.connect(path, isolation_level=None)) as there:
        there.execute("PRAGMA secure_delete = OFF")
        for each in commands:
            there.execute(each)


def test_what_is_deleted_is_not_in_the_file_any_more(database: Path) -> None:
    assert not clean_volume.pack(database)  # Nothing was deleted, so it does nothing.
    run(database, "DELETE FROM trace_info")
    assert b"ZEBRA" in database.read_bytes()
    assert clean_volume.pack(database)
    assert b"ZEBRA" not in database.read_bytes()
    assert not clean_volume.pack(database)


def test_what_was_deleted_before_it_first_ran_goes_too(tmp_path: Path) -> None:
    path = tmp_path / "mlflow.db"
    run(
        path, "CREATE TABLE trace_info (text TEXT)", "INSERT INTO trace_info VALUES ('ZEBRA')", "DELETE FROM trace_info"
    )
    assert b"ZEBRA" in path.read_bytes()
    assert clean_volume.pack(path) and b"ZEBRA" not in path.read_bytes()


def test_a_deletion_while_it_packs_is_packed_the_next_time(database: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    run(database, "DELETE FROM trace_info WHERE id < 25")
    connect: Callable[..., sqlite3.Connection] = sqlite3.connect

    class DeletesMeanwhile(sqlite3.Connection):
        def execute(self, command: str, *values: object) -> sqlite3.Cursor:
            done = super().execute(command, *values)  # type: ignore[arg-type]
            if command == "VACUUM":
                with closing(connect(database, isolation_level=None)) as other:
                    other.execute("DELETE FROM trace_info")
            return done

    with monkeypatch.context() as patch:
        patch.setattr(sqlite3, "connect", lambda *args, **more: connect(*args, **more, factory=DeletesMeanwhile))
        assert clean_volume.pack(database)
    assert clean_volume.pack(database) and b"ZEBRA" not in database.read_bytes()


def test_before_mlflow_has_made_its_database_there_is_nothing_to_do(tmp_path: Path) -> None:
    assert not clean_volume.pack(tmp_path / "mlflow.db") and not (tmp_path / "mlflow.db").exists()
    run(tmp_path / "mlflow.db", "CREATE TABLE other (text TEXT)")
    assert not clean_volume.pack(tmp_path / "mlflow.db")
