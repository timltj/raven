from collections.abc import Iterator
from pathlib import Path

import pytest

from raven.core.clock import set_clock
from tests.raven.crash import Crash
from tests.raven.harness import LOCAL, Harness


@pytest.fixture(autouse=True)
def local_time() -> None:
    """For a test of one part. The whole app sets it itself."""
    set_clock(LOCAL)


@pytest.fixture
def new(tmp_path: Path) -> Iterator[Harness]:
    """An app that nobody has paired. In every test, a person gets only what the owner saw on a card and tapped Send
    for."""
    harness = Harness(tmp_path)
    yield harness
    if harness.agent.is_on:
        harness.agent.stop()
    assert harness.not_tapped() == []
    if not harness.expects_bugs:  # The loop goes on after a bug, so a test could miss it.
        assert harness.events("work_failed", "update_unreadable", "write_refused") == []


@pytest.fixture
def harness(new: Harness) -> Harness:
    """The owner is paired and connected. Nobody has written yet."""
    return new.ready()


@pytest.fixture
def stop(harness: Harness, monkeypatch: pytest.MonkeyPatch) -> Crash:
    """Stops the app at a moment that the test chooses."""
    return Crash(harness, monkeypatch)
