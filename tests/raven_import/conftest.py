from collections.abc import Iterator
from pathlib import Path

import pytest

from tests.raven.fake_telegram import OWNER
from tests.raven.harness import MIRA, OWEN, PROFILES
from tests.raven_import.fake_export import Move


@pytest.fixture
def move(tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch) -> Iterator[Move]:
    """Mira and Owen wrote with the owner. In every test, no step prints a name, a word of a
    message or a part of a path."""
    move = Move(tmp_path, capsys, monkeypatch)
    move.export.says(MIRA, MIRA, 100, "2026-12-20 10:00", "hey PRIVATE-A")
    move.export.says(MIRA, OWNER, 101, "2026-12-20 10:01", "yo PRIVATE-B")
    move.export.says(MIRA, MIRA, 110, "2026-12-25 09:00", "u free? PRIVATE-C")
    move.export.says(OWEN, OWEN, 103, "2026-12-21 10:00", "match tmr PRIVATE-D")
    move.export.says(OWEN, OWNER, 104, "2026-12-21 10:05", "nah PRIVATE-E")
    yield move
    private = [
        "PRIVATE",
        "SESAME",
        "surname",
        str(tmp_path),
        "Telegram Export.html",
        *(name for name, _ in PROFILES.values()),
    ]
    assert [word for word in private if word.casefold() in move.printed.casefold()] == []
    assert "Traceback" not in move.printed
