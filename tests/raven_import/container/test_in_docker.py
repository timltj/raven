"""The whole way with the real script, image and Agent SDK, and with volumes of its own: from the list to the end.

No container here has a network. The export and the answers of Claude are made up.
"""

import os
import pty
import subprocess
from collections.abc import Iterator
from pathlib import Path
from uuid import uuid4

import pytest

from tests.conftest import ROOT, Build
from tests.raven.container import moves
from tests.raven.fake_telegram import OWNER
from tests.raven.harness import MIRA, OWEN
from tests.raven.sample_files import PDF
from tests.raven_import.fake_export import PASSWORD, Export
from tests.raven_import.test_people_list import NEWER

WITH_FAKE_API = """FROM raven-import:test
COPY raven_import/container/with_fake_api.py raven/container/fake_api.py /trial/
ENTRYPOINT ["python", "/trial/with_fake_api.py"]
"""


def _docker(*args: str, typed: str = "") -> str:
    done = subprocess.run(
        ["docker", *args], check=False, cwd=ROOT / "tests", capture_output=True, text=True, input=typed, timeout=600
    )
    assert done.returncode == 0, done.stderr[-3000:]
    return done.stdout.strip()


class Host(moves.Host):
    """With an export, and with volumes that only this test uses."""

    def __init__(self, folder: Path, name: str) -> None:
        super().__init__(folder, name)
        self.name = name
        self.export = folder / "downloads" / f"Telegram Export {PASSWORD}"
        self.people = self.project / "import-list/raven-import/people.txt"
        for each in (self.project / "me", self.export.parent):
            each.mkdir()
        services = (ROOT / "docker/compose.yaml").read_text()
        assert services.count("network_mode: bridge") == 1  # Not here: no container of this test has a network.
        (self.project / "docker/compose.yaml").write_text(
            services.replace("network_mode: bridge", "network_mode: none")
        )
        (self.project / ".env").write_text(
            "RAVEN_TELEGRAM_TOKEN=12:MADE-UP\nRAVEN_CLAUDE_TOKEN=MADE-UP\n"
            "RAVEN_NAME=Theo\nRAVEN_PRONOUNS=he/him\nRAVEN_TIME_ZONE=Australia/Perth\n"
        )
        (self.project / ".env").chmod(0o600)
        (self.project / "me/facts.md").write_text("Has a tortoise.\n")
        (self.project / "me/voice.md").write_text("Short.\n")

    def step(self, name: str, *typed: str) -> str:
        said = self.run("import", name, typed="".join(f"{line}\n" for line in typed))
        assert not [word for word in ("Mira", "Owen", "surname") if word in said]
        return said

    def look(self, *typed: str) -> str:
        """In a Terminal, as the owner has one."""
        mine, its = pty.openpty()
        command: list[str | Path] = ["/bin/sh", self.project / "raven", "import", "look"]
        with subprocess.Popen(command, stdin=its, stdout=its, stderr=its, env=self.env) as step:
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
            *("run", "--rm", "--network", "none", "--entrypoint", "sh", "-v", f"{self.name}-data:/data:{rights}"),
            *(f"{self.name}-import:local", "-c", f"cd /data && {command}"),
        )


@pytest.fixture
def host(tmp_path: Path, build: Build) -> Iterator[Host]:
    build("import")
    name = f"raven-test-09-{uuid4().hex[:8]}"
    _docker("build", "-q", "-f", "-", "-t", f"{name}-import:local", ".", typed=WITH_FAKE_API)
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
    host = Host(tmp_path, name)
    export.write(host.export)
    try:
        yield host
    finally:
        _docker("volume", "rm", "-f", f"{name}-data")
        _docker("image", "rm", "-f", f"{name}-import:local")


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
    assert "deleted" in said and said.count("folder") == 1  # Only in the question.
    assert not host.export.exists() and host.export.parent.exists() and not host.people.parent.parent.exists()
    # As after a stop, right when the export was gone.
    host.inside("""sed 's/"export_is_gone":false/"export_is_gone":true/' kept > import.json; rm kept""", "rw")
    assert "are deleted" in host.step("finish", str(host.export), "yes")
    files = host.inside("find . -type f").splitlines()
    assert "./app.json" in files and "./import.json" not in files and f"./chats/{MIRA}/memory/MEMORY.md" in files
    assert "SESAME" not in host.inside("grep -rl SESAME . || true")
