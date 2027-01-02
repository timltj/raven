"""Docker, as the tests call it."""

import subprocess

from tests.conftest import ROOT


def docker(*args: str, given: str | None = None, is_shown: bool = False) -> subprocess.CompletedProcess[str]:
    """In a session of its own, so that Ctrl-C ends only the program that called it. That one then cleans up. What a person can
    see may take as long as it needs."""
    return subprocess.run(
        ["docker", *args],
        cwd=ROOT,
        input=given,
        check=False,
        capture_output=not is_shown,
        text=True,
        timeout=None if is_shown else 600,
        start_new_session=True,
    )
