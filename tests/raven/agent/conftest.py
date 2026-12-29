import pytest

from tests.raven.world import World


@pytest.fixture
def world(world: World) -> World:
    """What the set-up said is gone, so all that the owner sees is from the test."""
    for message in list(world.telegram.bot_chat):
        world.telegram.owner_deletes(message)
    return world
