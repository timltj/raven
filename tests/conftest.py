"""What all tests share: which of them need Docker, and the images that those use."""

import fcntl
import os
import shutil
import subprocess
from collections.abc import Callable, Iterator
from pathlib import Path
from zoneinfo import available_timezones

import pytest

from tests.raven.container.account import SAME_ACCOUNT

ROOT = Path(__file__).parents[1]
Build = Callable[[str], str]


def pytest_addoption(parser: pytest.Parser) -> None:
    parser.addoption(
        "--part", default="1/1", help="Run only one part of the tests, such as 2/3. CI runs all parts at once."
    )


def pytest_collection_modifyitems(config: pytest.Config, items: list[pytest.Item]) -> None:
    """A file named `*_in_docker.py` needs Docker. All of its tests go to one worker, because they share a container, unless
    a test names another group."""
    for item in items:
        if item.path.stem.endswith("_in_docker"):
            item.add_marker(pytest.mark.docker)
            if not item.get_closest_marker("xdist_group"):
                item.add_marker(pytest.mark.xdist_group(item.path.stem))
    part, parts = map(int, config.getoption("--part").split("/"))
    items[:] = in_part(items, part, parts)


def in_part(items: list[pytest.Item], part: int, parts: int) -> list[pytest.Item]:
    """Each test is in exactly one part. A file with Docker stays whole, because its tests share a container."""
    assert 1 <= part <= parts
    files = sorted({item.path for item in items if item.get_closest_marker("docker")})
    others = [item for item in items if item.path not in files]
    mine = {*files[part - 1 :: parts]}
    chosen = {*map(id, others[part - 1 :: parts])}
    return [item for item in items if item.path in mine or id(item) in chosen]


@pytest.fixture(scope="session", autouse=True)
def time_zones() -> Iterator[None]:
    """The list never changes, and to read it takes longer than most tests."""
    found = available_timezones()
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr("raven.settings.available_timezones", lambda: found)
        yield


@pytest.fixture(scope="session", autouse=True)
def no_wait_for_the_disk() -> Iterator[None]:
    """`fsync` and `sync` only count after a power cut, which no test can show. Without it, the tests that write a lot are faster."""
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(os, "fsync", lambda file: None)
        patch.setattr(os, "sync", lambda: None)
        yield


@pytest.fixture(scope="session")
def build(tmp_path_factory: pytest.TempPathFactory) -> Build:
    """Builds a target of the Dockerfile and returns the id of the image. Not its name, which another worktree could use
    now too. One worker builds at a time, so the others find all of it in the cache."""
    if (
        shutil.which("docker") is None
        or subprocess.run(["docker", "info"], check=False, capture_output=True).returncode
    ):
        pytest.skip("needs Docker")

    def of(target: str) -> str:
        # Without provenance, which has the time of the build in it. Else each worker gets another id for the same image, and
        # a Docker with the containerd image store, as on GitHub, deletes the one that the other workers still use.
        options = ("-q", "--provenance=false", *SAME_ACCOUNT, "-f", "container/Dockerfile", "--target", target)
        with (tmp_path_factory.getbasetemp().parent / "build.lock").open("w") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            done = subprocess.run(
                ["docker", "build", *options, "-t", f"raven-{target}:test", "."],
                cwd=ROOT,
                check=False,
                capture_output=True,
                text=True,
                timeout=900,
            )
        assert done.returncode == 0, done.stderr[-3000:]
        return done.stdout.strip()

    return of
