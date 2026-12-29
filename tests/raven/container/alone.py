"""Two agents can run the tests with Docker at once, each in a worktree of its own. These locks are for what a computer has only
once. They hold for all of its processes, and end with the process at the latest."""

import fcntl
import tempfile
import time
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path


@contextmanager
def alone(*names: str) -> Iterator[str]:
    """Waits until one of these is free, and has it until the end."""
    while True:
        for name in names:
            with (Path(tempfile.gettempdir()) / f"raven-test-{name}.lock").open("w") as lock:
                try:
                    fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
                except BlockingIOError:
                    continue
                yield name
                return
        time.sleep(0.5)
