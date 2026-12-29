from collections.abc import Iterator
from pathlib import Path

import pytest

from raven.core.clock import set_clock
from tests.raven.stop import Stop
from tests.raven.world import LOCAL, World


@pytest.fixture(autouse=True)
def local_time() -> None:
    """For a test of one part. The whole app sets it itself."""
    set_clock(LOCAL)


@pytest.fixture
def new(tmp_path: Path) -> Iterator[World]:
    """An app that nobody has paired. In every test, a person gets only what the owner saw on a card and tapped Send
    for."""
    world = World(tmp_path)
    yield world
    if world.agent.is_on:
        world.agent.stop()
    assert world.not_tapped() == []
    if not world.expects_bugs:  # The loop goes on after a bug, so a test could miss it.
        assert world.events("work_failed", "update_unreadable", "write_refused") == []


@pytest.fixture
def world(new: World) -> World:
    """The owner is paired and connected. Nobody has written yet."""
    return new.ready()


@pytest.fixture
def stop(world: World, monkeypatch: pytest.MonkeyPatch) -> Stop:
    """Stops the app at a moment that the test chooses."""
    return Stop(world, monkeypatch)
