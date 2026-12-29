"""A step can stop at any moment, and nothing comes in twice or once the app has run."""

import os

import pytest

from tests.raven.world import OWEN
from tests.raven_import.made_up import Move


class Stopped(BaseException):
    pass


@pytest.fixture
def filled(move: Move) -> Move:
    """The chats of the export are in the volume."""
    move.save()
    move.run("list")
    move.owner_checks()
    assert "REFUSED" not in move.run("fill")
    return move


@pytest.mark.parametrize("step", ["fill", "rest", "again"])
def test_a_volume_in_which_the_app_has_run_is_refused(move: Move, step: str) -> None:
    move.fill()
    move.start().draft("ok", text="live message")
    before = move.stored()
    assert "REFUSED" in move.run(step, "all") and move.stored() == before


def test_a_stop_at_any_moment_loses_nothing(move: Move, monkeypatch: pytest.MonkeyPatch) -> None:
    """The import is stopped at each write in turn, and goes on after it."""
    move.sdk.learns_with = lambda side: {"memory": "- FACT\n", "gone": []}
    move.fill()
    whole, stops, left = _chats(move), 0, 0
    real = os.fsync

    def fsync(file: int) -> None:
        nonlocal left
        left -= 1
        if left == 0:
            raise Stopped
        real(file)

    for nth in range(1, 200):
        for path in sorted(move.data.rglob("*"), reverse=True):
            path.unlink() if path.is_file() else path.rmdir()
        move.sdk.sides.clear()
        left = nth
        monkeypatch.setattr(os, "fsync", fsync)
        try:
            for step in ("fill", "two"):
                move.run(step)
        except Stopped:
            stops += 1
        else:
            break
        finally:
            monkeypatch.setattr(os, "fsync", real)
        assert "REFUSED" not in move.run("fill")
        move.run("two")
        assert _chats(move) == whole and len(list(move.data.glob("chats/*/memory/MEMORY.md"))) == 2
        assert len(move.sdk.sides) <= 4  # Only the two that were going on come again.
    assert stops > 30


def test_a_chat_that_is_stored_isnt_read_from_the_export_again(filled: Move, monkeypatch: pytest.MonkeyPatch) -> None:
    history = filled.data / f"chats/{OWEN}/history.jsonl"
    before = history.stat().st_ino
    filled.run("fill")
    assert history.stat().st_ino == before


def _chats(move: Move) -> dict[str, bytes]:
    """The messages of each chat. The marks of the surnames differ, because each new volume has its own secret."""
    return {path.parent.name: path.read_bytes() for path in move.data.glob("chats/*/history.jsonl")}
