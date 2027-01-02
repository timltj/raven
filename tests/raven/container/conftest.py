from collections.abc import Iterator

import pytest

from tests.conftest import Build
from tests.raven.container.behind_proxy import FOR_THE_AGENT
from tests.raven.container.locks import alone
from tests.raven.container.run import docker
from tests.raven.container.stack import MIRA, Stack


@pytest.fixture(scope="module")
def stack(build: Build, tmp_path_factory: pytest.TempPathFactory) -> Iterator[Stack]:
    """A start of its own for each file, so that the files can run side by side."""
    with alone(*(each.replace("/", "-") for each in FOR_THE_AGENT)) as network:
        yield from _started(Stack(tmp_path_factory.mktemp("agent"), network.replace("-", "/")), build)


def _started(its: Stack, build: Build) -> Iterator[Stack]:
    try:
        for target, name in (("app", its.name), ("agent", its.agent), ("import", f"{its.name}-import")):
            assert docker("tag", build(target), f"{name}:local").returncode == 0
        its.start()
        # It goes on until the card for her is there.
        its.bot(("writes", MIRA, "Mira", "WORD-CHAT see you at the lake"), ("waits", 1))
        yield its
    finally:
        its.compose("down", "--volumes")
        # Not the one of the proxy, which others use too.
        docker("rmi", *(f"{its.name}{each}:local" for each in ("", "-agent", "-import")))
