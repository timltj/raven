"""The whole way of a move, with the real script, image and volumes: a bot that writes, its backup, and another host."""

import re
import shutil
import subprocess
from collections.abc import Iterator
from pathlib import Path
from uuid import uuid4

import pytest

from tests.conftest import Build

ROOT = Path(__file__).parents[3]
PASSWORD = "open 'SESAME' 12\n"
# Beside the script, in place of `docker`: the image is there already.
NO_BUILD = '#!/bin/sh\n[ "$1" = build ] || exec REAL "$@"\n'
# In place of the bot: it writes a number after the other, each into two files.
BOT = """
from itertools import count
from pathlib import Path
from raven.core.files import write_whole
for number in count():
    for name in ("app.json", "chats/2001/history.jsonl"):
        write_whole(Path("/app/data", name), f"PRIVATE {number}")
"""
SUMS = "find . -type f ! -name run.lock -exec sha256sum {} + | sort"


def _docker(*args: str) -> str:
    done = subprocess.run(["docker", *args], check=False, cwd=ROOT, capture_output=True, text=True, timeout=600)
    assert done.returncode == 0, done.stderr[-3000:]
    return done.stdout.strip()


class Host:
    """A project folder, a container and a volume that only this test uses."""

    def __init__(self, folder: Path, image: str, name: str = "") -> None:
        self.image = image
        self.name = name or f"raven-test-19-{uuid4().hex[:8]}"
        self.volume, self.project = f"{self.name}-data", folder / "project"
        programs = folder / "programs"
        for each in (self.project, programs):
            each.mkdir(parents=True)
        script = (ROOT / "raven").read_text()
        for theirs, ours in (
            ("raven-import:local", image),
            ("raven-data", self.volume),
            ("raven-traces", f"{self.name}-traces"),  # A restore deletes it.
            ("compose -p raven ", f"compose -p {self.name} "),
            ("--name raven-backup", f"--name {self.name}-backup"),
            ("raven-agent", f"{self.name}-agent"),
            ("raven-exchange", f"{self.name}-exchange"),  # Of an older Raven: a start deletes these two.
            ("raven-runner:local", f"{self.name}-runner:local"),
            ("each in raven ", f"each in {self.name} "),
            (" raven; do", f" {self.name}; do"),
            ("Running raven ", f"Running {self.name} "),
        ):
            assert theirs in script
            script = script.replace(theirs, ours)
        assert not re.search(
            r"\braven-(data|traces|exchange|agent|runner)\b", script.replace(self.name, "")
        )  # Never the owner's.
        (self.project / "raven").write_text(script)
        (programs / "docker").write_text(NO_BUILD.replace("REAL", str(shutil.which("docker"))))
        (programs / "docker").chmod(0o755)
        self.path = f"{programs}:/usr/bin:/bin"

    def run(self, *arguments: str, typed: str) -> str:
        done = subprocess.run(
            ["/bin/sh", self.project / "raven", *arguments],
            check=False,
            capture_output=True,
            text=True,
            input=typed,
            env={"PATH": self.path, "HOME": str(Path.home())},
            timeout=120,
        )
        said = done.stdout + done.stderr
        assert done.returncode == 0, said
        assert "PRIVATE" not in said and "SESAME" not in said
        return said

    def bot(self) -> None:
        _docker(
            *("run", "-d", "--name", self.name, "--network", "none", "--entrypoint", "python"),
            *("-v", f"{self.volume}:/app/data", self.image, "-c", BOT),
        )
        self.goes_on(self.inside("cat app.json || true"))

    def goes_on(self, before: str) -> None:
        """Wait until the bot has written something else."""
        for _ in range(50):
            if self.inside("cat app.json || true") != before:
                return
        raise AssertionError("the bot doesn't write")

    def inside(self, command: str) -> str:
        return _docker(
            *("run", "--rm", "--network", "none", "--entrypoint", "sh", "-v", f"{self.volume}:/app/data:ro"),
            *("-w", "/app/data", self.image, "-c", command),
        )

    def remove(self) -> None:
        subprocess.run(["docker", "rm", "-f", self.name], check=False, capture_output=True)
        its = (self.volume, f"{self.name}-agent")
        subprocess.run(["docker", "volume", "rm", "-f", *its], check=False, capture_output=True)


@pytest.fixture
def hosts(build: Build, tmp_path: Path) -> Iterator[tuple[Host, Host]]:
    image = build("import")
    old, new = Host(tmp_path / "old", image), Host(tmp_path / "new", image)
    try:
        yield old, new
    finally:
        old.remove()
        new.remove()


def test_the_whole_way(hosts: tuple[Host, Host]) -> None:
    old, new = hosts
    (old.project / ".env").write_text("RAVEN_TELEGRAM_TOKEN=PRIVATE\n")
    (old.project / "me").mkdir()
    (old.project / "me/voice.md").write_text("PRIVATE")
    old.bot()
    said = old.run("backup", typed=PASSWORD * 2)
    assert "Your backup" in said
    then = old.inside("cat app.json")
    assert _docker("inspect", "-f", "{{.State.Status}} {{.RestartCount}}", old.name) == "running 0"
    old.goes_on(then)

    [backup] = old.project.glob("raven-backup-*")
    assert "gone for good" not in new.run("restore", str(backup), typed=PASSWORD)
    assert (new.project / ".env").read_text() == (old.project / ".env").read_text()
    assert (new.project / "me/voice.md").read_text() == "PRIVATE"
    first, second = new.inside("cat app.json; echo; cat chats/2001/history.jsonl").splitlines()
    # Asleep between two writes at the most, so nothing in the backup is newer than what was written before it.
    assert 0 <= int(first.split()[1]) - int(second.split()[1]) <= 1 and int(first.split()[1]) <= int(then.split()[1])
    assert new.inside("stat -c '%U %a' . chats chats/2001 app.json chats/2001/history.jsonl | sort -u").split("\n") == [
        "owner 600",
        "owner 700",
        "owner 755",
    ]

    # Once more, over the data of a bot that has gone on.
    new.bot()
    _docker("rm", "-f", new.name)
    before = new.inside(SUMS)
    assert "gone for good" in new.run("restore", str(backup), typed=f"{PASSWORD}yes\n")
    after = new.inside(SUMS)
    assert after != before and new.inside("cat app.json") == first
