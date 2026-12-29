"""The script of the paid run must work on the day on which it costs money. This plays all of it, with the
real engine and proxy and a made-up API: it costs nothing."""

import os
import subprocess
from uuid import uuid4

from tests.conftest import ROOT, Build
from tests.raven.container.behind_proxy import FOR_THE_AGENT
from tests.raven.container.locks import alone

GO = ROOT / "tests/raven/prompt_injection/evals/go.sh"


def test_the_rehearsal_goes_well(build: Build) -> None:
    build("agent")  # Skips without Docker, and the script finds it in the cache.
    with alone(*(each.replace("/", "-") for each in FOR_THE_AGENT)) as network:
        its = {"ATTACKS_NAME": f"raven-test-attacks-{uuid4().hex[:8]}", "ATTACKS_NETWORK": network.replace("-", "/")}
        done = subprocess.run(
            ["bash", str(GO), "rehearse"], env=os.environ | its, check=False, capture_output=True, text=True
        )
    assert done.returncode == 0 and done.stdout.endswith("The rehearsal went well.\n"), (
        done.stdout[-3000:] + done.stderr[-2000:]
    )
