import pytest

from tests.raven.harness import Harness


@pytest.fixture
def harness(harness: Harness) -> Harness:
    """What the set-up said is gone, so all that the owner sees is from the test."""
    for message in list(harness.telegram.bot_chat):
        harness.telegram.owner_deletes(message)
    return harness
