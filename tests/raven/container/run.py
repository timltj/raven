"""Docker, as the tests call it."""

import os
import subprocess

from tests.conftest import ROOT


def docker(
    *args: str, given: str | None = None, environment: dict[str, str] | None = None
) -> subprocess.CompletedProcess[str]:
    env = os.environ | (environment or {})
    return subprocess.run(
        ["docker", *args], cwd=ROOT, input=given, env=env, check=False, capture_output=True, text=True, timeout=600
    )
