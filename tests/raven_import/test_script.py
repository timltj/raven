"""`./raven import`, in the shell of a Mac and in Debian's, with a fake `docker` that records how it is called.

The name of the export's folder has the password. Every list of programs shows arguments, so neither may be in one.
"""

import json
import os
import pty
import re
import shutil
import subprocess
import sys
from itertools import pairwise
from pathlib import Path
from typing import Any

import pytest

SCRIPT = Path(__file__).parents[2] / "raven"
PASSWORD = "p w\\%=9'OPENSESAME"
FAKE = f"""#!{sys.executable}
import json, os, sys
from pathlib import Path
home, args = Path(os.environ["HOME"]), sys.argv[1:]
typed = sys.stdin.read() if "-T" in args else ""
with open(home / "calls", "a") as calls:
    print(json.dumps({{"args": args, "typed": typed, "env": dict(os.environ)}}), file=calls)
if "run" in args and (home / "docker-fails").exists():
    sys.exit("docker: invalid mount config: " + " ".join(args))
"""


class Host:
    def __init__(self, folder: Path, shell: str, system: str) -> None:
        self.shell = shell
        self.home, self.project, programs = folder / "home", folder / "project", folder / "programs"
        for each in (self.home, self.project, programs):
            each.mkdir()
        shutil.copy(SCRIPT, self.project)
        (self.project / ".env").touch()
        (self.project / "me").mkdir()
        self.programs = programs
        awake = '#!/bin/sh\necho "$@" >> "$HOME/awake"\n'
        for name, program in (("docker", FAKE), ("uname", f"#!/bin/sh\necho {system}\n"), ("caffeinate", awake)):
            (programs / name).write_text(program)
            (programs / name).chmod(0o755)
        self.path = f"{programs}:/usr/bin:/bin"
        self.export = self.home / "Down, loads (1)" / f"Telegram Export {PASSWORD}"
        self.export.mkdir(parents=True)

    def run(self, *arguments: str, typed: str = "") -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [self.shell, self.project / "raven", "import", *arguments],
            cwd="/",
            check=False,
            capture_output=True,
            text=True,
            input=typed,
            env={"PATH": self.path, "HOME": str(self.home)},
        )

    def calls(self) -> list[dict[str, Any]]:
        path = self.home / "calls"
        return [json.loads(line) for line in path.read_text().splitlines()] if path.exists() else []

    def container(self) -> dict[str, Any]:
        [call] = [each for each in self.calls() if "run" in each["args"]]
        return call


@pytest.fixture(params=[("/bin/sh", "Darwin"), ("/bin/dash", "Linux")], ids=["mac", "linux"])
def host(tmp_path: Path, request: pytest.FixtureRequest) -> Host:
    shell, system = request.param
    if not Path(shell).exists():
        pytest.skip(f"needs {shell}")
    return Host(tmp_path, shell, system)


def mounts(call: dict[str, Any]) -> dict[str, tuple[str, bool]]:
    """By the place in the container: what is there, and if it can be changed."""
    found = {}
    for option, given in pairwise(call["args"]):
        if option == "-v":
            source, place, *rights = given.split(":")
            found[place] = (source, rights != ["ro"])
    return found


def test_on_linux_the_account_in_the_image_has_the_number_of_the_owners(host: Host) -> None:
    for name, says in (("uname", "Linux"), ("id", "1001")):
        (host.programs / name).write_text(f"#!/bin/sh\necho {says}\n")
        (host.programs / name).chmod(0o755)
    assert host.run("rest").returncode == 0
    [build] = [call["env"] for call in host.calls() if "build" in call["args"]]
    assert build["RAVEN_UID"] == "1001"  # `compose.yaml` gives it to the image: see `test_container.py`.


def as_dragged(path: Path) -> str:
    """What Terminal types when someone drags a folder into it."""
    return re.sub(r"([^\w/.-])", r"\\\1", str(path)) + " "


def test_the_folder_and_the_password_go_only_through_the_input(host: Host) -> None:
    result = host.run("list", typed=f"{as_dragged(host.export)}\n{PASSWORD}\n")
    assert result.returncode == 0, result.stderr
    assert host.container()["typed"] == f"/exports/{host.export.name}\n{PASSWORD}\n"
    seen = json.dumps([[call["args"], call["env"]] for call in host.calls()]) + result.stdout + result.stderr
    assert "SESAME" not in seen
    assert "SESAME" not in "".join(path.name for path in host.project.rglob("*"))


def test_each_step_gets_only_what_it_needs(host: Host) -> None:
    project, exports = host.project.resolve(), str(host.export.parent.resolve())
    settings, me = {"/app/.env": (str(project / ".env"), False)}, {"/app/me": (str(project / "me"), False)}
    people, data = {"/host": (str(project / "import-list"), True)}, {"/app/data": ("raven-data", True)}
    export, typed = {"/exports": (exports, False)}, f"{host.export}\n{PASSWORD}\n"
    for step, lines, wanted, service in (
        ("list", typed, settings | export | people, "import"),
        ("fill", typed, settings | export | people | data, "import"),
        ("two", "", settings | me | data, "import-with-claude"),
        ("rest", "", settings | me | data, "import-with-claude"),
        ("again", f"{typed}all\n", settings | export | data, "import"),
        ("finish", f"{host.export}\nyes\n", {"/exports": (exports, True)} | people | data, "import"),
    ):
        assert host.run(step, typed=lines).returncode == 0
        call = host.container()
        assert mounts(call) == wanted, step
        assert call["args"][-2:] == [service, step] and "--rm" in call["args"]
        (host.home / "calls").unlink()


def test_an_export_that_docker_cannot_mount_is_refused(host: Host) -> None:
    export = host.home / "PRIVATE 10:30" / host.export.name
    export.mkdir(parents=True)
    result = host.run("list", typed=f"{export}\n{PASSWORD}\n")
    assert result.returncode == 1 and "colon" in result.stderr and "Move" in result.stderr
    assert "PRIVATE" not in result.stdout + result.stderr and "SESAME" not in result.stdout + result.stderr
    assert not [call for call in host.calls() if "run" in call["args"]]


def test_an_export_in_a_folder_that_has_the_password_too_is_refused(host: Host) -> None:
    """That folder would be an argument."""
    inner = host.export / "Telegram Export"
    inner.mkdir()
    result = host.run("list", typed=f"{inner}\n{PASSWORD}\n")
    assert result.returncode == 1 and "Move" in result.stderr and "SESAME" not in result.stderr
    assert not [call for call in host.calls() if "run" in call["args"]]


def test_finish_goes_on_if_the_export_is_gone_already(host: Host) -> None:
    """The program knows if it deleted the export before a stop. The script only says that nothing is there."""
    shutil.rmtree(host.export)
    result = host.run("finish", typed=f"{host.export}\nyes\n")
    assert result.returncode == 0 and "SESAME" not in result.stdout + result.stderr
    assert host.container()["typed"] == "/exports/\nyes\n" and "/exports" not in mounts(host.container())


@pytest.mark.parametrize("trouble", ["closed", "gone", "Docker fails"])
def test_no_error_shows_the_name_of_the_folder(host: Host, trouble: str) -> None:
    """The shell and its programs like to quote the path that didn't work."""
    if trouble == "gone":
        shutil.rmtree(host.export)
    if trouble == "closed":
        host.export.chmod(0)
    if trouble == "Docker fails":
        (host.home / "docker-fails").touch()
    result = host.run("list", typed=f"{host.export}\n{PASSWORD}\n")
    if trouble == "closed":
        host.export.chmod(0o700)
    assert result.returncode != 0 and result.stderr
    assert "SESAME" not in json.dumps([call["args"] for call in host.calls()]) + result.stdout + result.stderr


def test_a_look_at_the_memories_needs_a_terminal_and_can_change_nothing(host: Host) -> None:
    result = host.run("look", typed="1\n")
    assert result.returncode == 1 and "Terminal" in result.stderr
    assert not [call for call in host.calls() if "run" in call["args"]]
    terminal, its = pty.openpty()
    command: list[str | Path] = [host.shell, host.project / "raven", "import", "look"]
    env = {"PATH": host.path, "HOME": str(host.home)}
    assert subprocess.run(command, check=False, stdin=its, stdout=its, stderr=its, env=env).returncode == 0
    os.close(its)
    os.close(terminal)
    assert mounts(host.container()) == {"/app/data": ("raven-data", False)}
    assert host.container()["args"][-2:] == ["import", "look"]


def test_a_mac_stays_awake_as_long_as_the_step_takes(host: Host) -> None:
    assert host.run("rest").returncode == 0
    awake = host.home / "awake"
    assert re.fullmatch(r"-i -w \d+\n", awake.read_text()) if host.shell == "/bin/sh" else not awake.exists()


def test_the_help_has_all_steps_in_their_order_and_a_typing_error_fails(host: Host) -> None:
    asked, wrong = host.run(), host.run("lst")
    steps = re.findall(r"^  (\w+)  ", asked.stdout, flags=re.MULTILINE)
    assert steps == ["list", "fill", "two", "rest", "look", "again", "finish"]
    assert (asked.returncode, wrong.returncode) == (0, 1) and wrong.stderr == asked.stdout
    assert host.calls() == []


def test_without_the_settings_nothing_starts(host: Host) -> None:
    """Docker would make a folder in place of the file."""
    (host.project / ".env").unlink()
    result = host.run("fill", typed=f"{host.export}\n{PASSWORD}\n")
    assert result.returncode == 1 and ".env.sample" in result.stderr and "SESAME" not in result.stderr
    assert not [call for call in host.calls() if "run" in call["args"]]
