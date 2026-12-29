"""The whole way with the real script, image and Agent SDK, and with volumes of its own: from the list to the end.

No container here has a network. The export and the answers of Claude are made up.
"""

import os
import pty
import shutil
import subprocess
from collections.abc import Iterator
from pathlib import Path
from uuid import uuid4

import pytest

from tests.conftest import Build
from tests.raven.fake_telegram import OWNER
from tests.raven.made_up_files import PDF
from tests.raven.world import MIRA, OWEN
from tests.raven_import.made_up import PASSWORD, Export
from tests.raven_import.test_people_list import NEWER

ROOT = Path(__file__).parents[3]
WITH_FAKE_API = """FROM raven-import:test
COPY raven_import/container/with_fake_api.py raven/container/fake_api.py /trial/
ENTRYPOINT ["python", "/trial/with_fake_api.py"]
"""
# Beside the script, in place of `docker`: the image is there already, and nothing gets a network.
NO_NETWORK = """#!/bin/bash
case "$1" in
build) exit 0 ;;
run) shift; case " $* " in *" --network none "*) exec REAL run "$@" ;; *) exec REAL run --network none "$@" ;; esac ;;
*) exec REAL "$@" ;;
esac
"""


def _docker(*args: str, typed: str = "") -> str:
    done = subprocess.run(
        ["docker", *args], check=False, cwd=ROOT / "tests", capture_output=True, text=True, input=typed, timeout=600
    )
    assert done.returncode == 0, done.stderr[-3000:]
    return done.stdout.strip()


class Host:
    """A project folder and Docker volumes that only this test uses."""

    def __init__(self, folder: Path, image: str, volume: str) -> None:
        self.folder, self.image, self.volume = folder, image, volume
        self.export = folder / "downloads" / f"Telegram Export {PASSWORD}"
        self.people = folder / "project/import-list/raven-import/people.txt"
        project, programs = folder / "project", folder / "programs"
        for each in (project / "me", programs, self.export.parent):
            each.mkdir(parents=True)
        script = (ROOT / "raven-import").read_text()
        for name, ours in (
            ("raven-import:local", image),
            ("raven-data", volume),
            ("--name raven-import", f"--name {volume}"),
        ):
            assert name in script
            script = script.replace(name, ours)
        (project / "raven-import").write_text(script)
        (project / "raven-import").chmod(0o755)
        (project / ".env").write_text(
            "RAVEN_TELEGRAM_TOKEN=12:MADE-UP\nRAVEN_CLAUDE_TOKEN=MADE-UP\n"
            "RAVEN_NAME=Theo\nRAVEN_PRONOUNS=he/him\nRAVEN_TIME_ZONE=Australia/Perth\n"
        )
        (project / ".env").chmod(0o600)
        (project / "me/facts.md").write_text("Has a tortoise.\n")
        (project / "me/voice.md").write_text("Short.\n")
        (programs / "docker").write_text(NO_NETWORK.replace("REAL", str(shutil.which("docker"))))
        (programs / "docker").chmod(0o755)
        self.env = {**os.environ, "PATH": f"{programs}:{os.environ['PATH']}"}

    def step(self, name: str, *typed: str) -> str:
        done = subprocess.run(
            [self.folder / "project/raven-import", name],
            check=False,
            capture_output=True,
            text=True,
            input="".join(f"{line}\n" for line in typed),
            env=self.env,
            timeout=300,
        )
        said = done.stdout + done.stderr
        assert done.returncode == 0, said
        assert not [word for word in ("PRIVATE", "SESAME", "Mira", "Owen", "surname") if word in said]
        return said

    def look(self, *typed: str) -> str:
        """In a Terminal, as the owner has one."""
        mine, its = pty.openpty()
        with subprocess.Popen(
            [self.folder / "project/raven-import", "look"], stdin=its, stdout=its, stderr=its, env=self.env
        ) as step:
            os.close(its)
            os.write(mine, "".join(f"{line}\n" for line in typed).encode())
            seen = b""
            while True:
                try:
                    part = os.read(mine, 4096)
                except OSError:  # Linux says so at the end.
                    break
                if not part:
                    break
                seen += part
            assert step.wait(60) == 0, seen
        os.close(mine)
        return seen.decode()

    def inside(self, command: str, rights: str = "ro") -> str:
        return _docker(
            *("run", "--rm", "--network", "none", "--entrypoint", "sh", "-v", f"{self.volume}:/data:{rights}"),
            *(self.image, "-c", f"cd /data && {command}"),
        )


@pytest.fixture(scope="module")
def image(build: Build) -> Iterator[str]:
    build("import")
    tag = f"raven-import:test-{uuid4().hex[:8]}"
    _docker("build", "-q", "-f", "-", "-t", tag, ".", typed=WITH_FAKE_API)
    yield tag
    _docker("image", "rm", "-f", tag)


@pytest.fixture
def host(tmp_path: Path, image: str) -> Iterator[Host]:
    export = Export()
    for person, sender, number, when, text in (
        (MIRA, MIRA, 100, "2026-12-20 10:00", "hey PRIVATE-A"),
        (MIRA, OWNER, 101, "2026-12-20 10:01", "yo PRIVATE-B"),
        (OWEN, OWEN, 103, "2026-12-21 10:00", "match tmr PRIVATE-D"),
        (OWEN, OWNER, 104, "2026-12-21 10:05", "nah PRIVATE-E"),
        (NEWER, NEWER, 105, "2026-12-22 10:00", "new here PRIVATE-G"),
        (NEWER, OWNER, 106, "2026-12-22 10:05", "hey PRIVATE-H"),
    ):
        export.says(person, sender, number, when, text)
    export.sends(MIRA, MIRA, 107, "2026-12-22 11:00", "file", PDF, name="PRIVATE.pdf")
    export.sends(MIRA, MIRA, 108, "2026-12-22 11:01", "video")
    host = Host(tmp_path, image, f"raven-test-09-{uuid4().hex[:8]}")
    export.write(host.export)
    try:
        yield host
    finally:
        subprocess.run(["docker", "volume", "rm", "-f", host.volume], check=False, capture_output=True)


def test_the_whole_way(host: Host) -> None:
    export = (str(host.export), PASSWORD)
    assert "3 people are on the list" in host.step("list", *export)
    lines = host.people.read_text().splitlines()
    host.people.write_text("".join(f"{line}\n" for line in lines if not line.startswith("NOT CHECKED")))
    assert "3 chats with 8 messages" in host.step("fill", *export)
    assert host.inside(f"wc -c < chats/{MIRA}/attachments/107").strip() == str(len(PDF))
    assert "2 of 3 chats are read" in host.step("two")
    assert "3 of 3 chats are read" in host.step("rest")

    seen = host.look("1", "2", "")
    assert "Wrote PRIVATE-A PRIVATE-B" in seen and "Wrote PRIVATE-D PRIVATE-E" in seen
    host.step("again", *export, "all")
    assert "3 of 3 chats are read" in host.step("rest")
    assert "PRIVATE-G" in host.inside(f"cat chats/{NEWER}/memory/MEMORY.md")

    host.inside("cp import.json kept", "rw")
    said = host.step("finish", str(host.export), "yes")
    assert "deleted" in said and "folder" not in said
    assert not host.export.exists() and host.export.parent.exists() and not host.people.parent.parent.exists()
    # As after a stop, right when the export was gone.
    host.inside("""sed 's/"export_is_gone":false/"export_is_gone":true/' kept > import.json; rm kept""", "rw")
    assert "are deleted" in host.step("finish", str(host.export), "yes")
    files = host.inside("find . -type f").splitlines()
    assert "./app.json" in files and "./import.json" not in files and f"./chats/{MIRA}/memory/MEMORY.md" in files
    assert "SESAME" not in host.inside("grep -rl SESAME . || true")


def test_the_image_of_the_app_has_nothing_of_the_import(build: Build) -> None:
    """`cryptography` is there, because the client of MLflow needs it."""
    others = ["raven_import", "raven_agent", "claude_agent_sdk"]
    look = f"from importlib.util import find_spec as f; print(bool(f('raven')), [each for each in {others} if f(each)])"
    assert _docker("run", "--rm", "--network", "none", build("app"), "python", "-c", look) == "True []"
