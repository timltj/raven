"""The program of the paid run must work on the day on which it costs money. This plays all of it, with the
real engine and proxy and a made-up API: it costs nothing."""

import signal
import subprocess
import sys
import time
from collections.abc import Iterator
from uuid import uuid4

import pytest

from tests.conftest import ROOT, Build
from tests.raven.container.behind_proxy import FOR_THE_AGENT
from tests.raven.container.locks import alone
from tests.raven.container.run import docker
from tests.raven.prompt_injection.evals.go import LOCKS

# As from the command line, but with a name and a network of the test.
GO = "import sys; from tests.raven.prompt_injection.evals.go import main; main(name=sys.argv.pop(), network=sys.argv.pop())"


class Rehearsal:
    def __init__(self, network: str) -> None:
        self.name, self._network = f"raven-test-{uuid4().hex[:8]}", network

    def start(self) -> subprocess.Popen[str]:
        command = [sys.executable, "-c", GO, "rehearse", self._network, self.name]
        return subprocess.Popen(command, cwd=ROOT, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)

    def wait_for_the_players(self, its: subprocess.Popen[str], killed: str = "") -> str:
        """Returns the id of the first one, which isn't the one of a run that was killed."""
        while (found := docker("ps", "-q", "--filter", f"name=^{self.name}-player-1$").stdout) in ("", killed):
            assert its.poll() is None, its.communicate()[0][-3000:]
            time.sleep(0.5)
        return found

    def left(self) -> str:
        every = (("ps", "-a"), ("volume", "ls"), ("network", "ls"), ("images",))
        return "".join(line for each in every for line in docker(*each).stdout.splitlines() if self.name in line)


@pytest.fixture
def rehearsal(build: Build) -> Iterator[Rehearsal]:
    build("agent")  # Skips without Docker, and the program finds it in the cache.
    with alone(*(each.replace("/", "-") for each in FOR_THE_AGENT)) as network:
        yield (its := Rehearsal(network.replace("-", "/")))
        (LOCKS / f"{its.name}.lock").unlink()


def test_the_rehearsal_goes_well_also_if_a_second_one_is_refused_beside_it(rehearsal: Rehearsal) -> None:
    first = rehearsal.start()
    rehearsal.wait_for_the_players(first)
    every = docker("ps", "-aq", "--filter", f"name=^{rehearsal.name}-").stdout.split()
    assert "MADE-UP" not in docker("inspect", *every).stdout  # Both logins of the rehearsal begin with this.
    second = rehearsal.start()
    assert "It runs already" in second.communicate(timeout=60)[0] and second.returncode == 1
    said = first.communicate(timeout=600)[0]
    assert first.returncode == 0 and said.endswith("The rehearsal went well.\n"), said[-3000:]
    assert not rehearsal.left()


def test_after_ctrl_c_nothing_is_left_also_not_of_a_run_that_was_killed_before(rehearsal: Rehearsal) -> None:
    killed = rehearsal.start()
    its_player = rehearsal.wait_for_the_players(killed)
    killed.kill()
    killed.wait()
    its = rehearsal.start()
    rehearsal.wait_for_the_players(its, its_player)
    its.send_signal(signal.SIGINT)
    assert its.wait(60) == 130 and not rehearsal.left()
