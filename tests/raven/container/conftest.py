from collections.abc import Iterator

import pytest

from tests.conftest import Build
from tests.raven.container.alone import alone
from tests.raven.container.behind_proxy import FOR_THE_AGENT
from tests.raven.container.both import MIRA, Both
from tests.raven.container.run import docker


@pytest.fixture(scope="module")
def both(build: Build, tmp_path_factory: pytest.TempPathFactory) -> Iterator[Both]:
    """A start of its own for each file, so that the files can run side by side."""
    with alone(*(each.replace("/", "-") for each in FOR_THE_AGENT)) as network:
        yield from _started(Both(tmp_path_factory.mktemp("agent"), network.replace("-", "/")), build)


def _started(its: Both, build: Build) -> Iterator[Both]:
    try:
        for target, name in (("app", its.name), ("agent", its.agent)):
            assert docker("tag", build(target), f"{name}:test").returncode == 0
        its.start()
        # It goes on until the card for her is there.
        its.bot(("writes", MIRA, "Mira", "WORD-CHAT see you at the lake"), ("waits", 1))
        yield its
    finally:
        its.compose("down", "--volumes")
        docker(
            "volume", "rm", "--force", f"{its.name}-data", f"{its.agent}"
        )  # Those of a restore, which Compose doesn't know.
        docker("rmi", f"{its.name}:test", f"{its.agent}:test")  # Not the one of the proxy, which others use too.
