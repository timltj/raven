"""The `raven-import` script, with a fake `docker` that records how it is called.

The name of the export's folder has the password. Every list of programs shows arguments, so neither may be in one.
"""

import json
import re
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest

SCRIPT = Path(__file__).parents[2] / "raven-import"
PASSWORD = "p w\\%=9'OPENSESAME"
FAKE = f"""#!{sys.executable}
import json, os, sys
from pathlib import Path
home, args = Path(os.environ["HOME"]), sys.argv[1:]
typed = sys.stdin.read() if args[0] == "run" else ""
with open(home / "calls", "a") as calls:
    print(json.dumps({{"args": args, "typed": typed, "env": dict(os.environ)}}), file=calls)
if args[0] == "run" and (home / "docker-fails").exists():
    sys.exit("docker: invalid mount config: " + " ".join(args))
"""


class Host:
    def __init__(self, folder: Path) -> None:
        self.home, self.project, programs = folder / "home", folder / "project", folder / "programs"
        for each in (self.home, self.project, programs):
            each.mkdir()
        shutil.copy(SCRIPT, self.project)
        (self.project / ".env").touch()
        (self.project / "me").mkdir()
        self.programs = programs
        (programs / "docker").write_text(FAKE)
        (programs / "docker").chmod(0o755)
        self.path = f"{programs}:/usr/bin:/bin"
        self.export = self.home / "Down loads" / f"Telegram Export {PASSWORD}"
        self.export.mkdir(parents=True)

    def run(self, *arguments: str, typed: str = "") -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [self.project / "raven-import", *arguments],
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
        [call] = [each for each in self.calls() if each["args"][0] == "run"]
        return call


@pytest.fixture
def host(tmp_path: Path) -> Host:
    return Host(tmp_path)


def mounts(call: dict[str, Any]) -> dict[str, tuple[str, bool]]:
    """By the place in the container: what is there, and if it can be changed."""
    found = {}
    for given in call["args"]:
        if given.startswith("type="):
            parts = dict(part.partition("=")[::2] for part in given.split(","))
            found[parts["dst"]] = (parts["src"], "readonly" not in parts)
    return found


@pytest.mark.parametrize(
    ("system", "account", "in_the_image", "keeps_awake"),
    [("Darwin", 501, 1000, True), ("Linux", 1001, 1001, False), ("Linux", 0, 1000, False)],
)
def test_it_works_on_a_mac_and_on_linux(
    host: Host, system: str, account: int, in_the_image: int, keeps_awake: bool
) -> None:
    for name, does in (
        ("uname", f"echo {system}"),
        ("id", f"echo {account}"),
        ("caffeinate", 'touch ~/awake; "${@:2}"'),
    ):
        (host.programs / name).write_text(f"#!/bin/bash\n{does}\n")
        (host.programs / name).chmod(0o755)
    result = host.run("rest")
    assert result.returncode == 0, result.stderr
    [build] = [call["args"] for call in host.calls() if call["args"][0] == "build"]
    assert f"RAVEN_UID={in_the_image}" in build and (host.home / "awake").exists() == keeps_awake
    assert host.container()["args"][0] == "run"


def as_dragged(path: Path) -> str:
    """What Terminal types when someone drags a folder into it."""
    return re.sub(r"([^\w/.-])", r"\\\1", str(path)) + " "


@pytest.mark.parametrize("written", ["as it is", "dragged", "with ~"])
def test_the_folder_and_the_password_go_only_through_the_input(host: Host, written: str) -> None:
    folder = {
        "as it is": str(host.export),
        "dragged": as_dragged(host.export),
        "with ~": f"~/{host.export.relative_to(host.home)}/",
    }[written]
    result = host.run("list", typed=f"{folder}\n{PASSWORD}\n")
    assert result.returncode == 0, result.stderr
    assert host.container()["typed"] == f"/exports/{host.export.name}\n{PASSWORD}\n"
    seen = json.dumps([[call["args"], call["env"]] for call in host.calls()]) + result.stdout + result.stderr
    assert "SESAME" not in seen
    assert "SESAME" not in "".join(path.name for path in host.project.rglob("*"))


def test_each_step_gets_only_what_it_needs(host: Host) -> None:
    project, exports = host.project.resolve(), str(host.export.parent.resolve())
    data = ("raven-data", True)
    people, me = (str(project / "import-list"), True), (str(project / "me"), False)
    secrets = (str(project / ".env"), False)
    export = f"{host.export}\n{PASSWORD}\n"
    for step, typed, wanted, network in (
        ("list", export, {"/app/.env": secrets, "/exports": (exports, False), "/host": people}, False),
        (
            "fill",
            export,
            {"/app/.env": secrets, "/exports": (exports, False), "/host": people, "/app/data": data},
            False,
        ),
        ("two", "", {"/app/data": data, "/app/me": me, "/app/.env": secrets}, True),
        ("rest", "", {"/app/data": data, "/app/me": me, "/app/.env": secrets}, True),
        (
            "again",
            f"{export}all\n",
            {"/app/.env": secrets, "/exports": (exports, False), "/app/data": data},
            False,
        ),
        ("finish", f"{host.export}\nyes\n", {"/exports": (exports, True), "/host": people, "/app/data": data}, False),
    ):
        assert host.run(step, typed=typed).returncode == 0
        call = host.container()
        assert mounts(call) == wanted, step
        assert ("--network none" not in " ".join(call["args"])) is network
        for needed in ("--rm", "--log-driver none", "--read-only", "--cap-drop ALL", "no-new-privileges:true"):
            assert needed in " ".join(call["args"])
        (host.home / "calls").unlink()


def test_an_export_in_a_folder_that_has_the_password_too_is_refused(host: Host) -> None:
    """That folder would be an argument."""
    inner = host.export / "Telegram Export"
    inner.mkdir()
    result = host.run("list", typed=f"{inner}\n{PASSWORD}\n")
    assert result.returncode == 1 and "Move" in result.stderr and "SESAME" not in result.stderr
    assert not [call for call in host.calls() if call["args"][0] == "run"]


@pytest.mark.parametrize("typed", ["", "/nothing/here\n", "\n"])
def test_a_folder_that_is_not_there_starts_nothing(host: Host, typed: str) -> None:
    assert host.run("list", typed=typed).returncode == 1
    assert not [call for call in host.calls() if call["args"][0] == "run"]


def test_finish_goes_on_if_the_export_is_gone_already(host: Host) -> None:
    """The program knows if it deleted the export before a stop. The script only says that nothing is there."""
    shutil.rmtree(host.export)
    result = host.run("finish", typed=f"{host.export}\nyes\n")
    assert result.returncode == 0 and "SESAME" not in result.stdout + result.stderr
    assert host.container()["typed"] == "/exports/\nyes\n" and "/exports" not in mounts(host.container())


@pytest.mark.parametrize("step", ["list", "fill", "again", "finish"])
@pytest.mark.parametrize("trouble", ["closed", "closed around", "gone", "a file", "too long", "Docker fails"])
def test_no_error_shows_the_name_of_the_folder(host: Host, step: str, trouble: str) -> None:
    """The shell and its programs like to quote the path that didn't work."""
    typed, closed = str(host.export), {"closed": host.export, "closed around": host.export.parent}.get(trouble)
    if trouble == "gone":
        shutil.rmtree(host.export)
    if trouble == "a file":
        shutil.rmtree(host.export)
        host.export.touch()
    if trouble == "too long":
        typed += "x" * 5000
    if trouble == "Docker fails":
        (host.home / "docker-fails").touch()
    if closed:
        closed.chmod(0)
    try:
        result = host.run(step, typed=f"{typed}\n{PASSWORD}\nyes\n")
    finally:
        if closed:
            closed.chmod(0o700)
    seen = json.dumps([call["args"] for call in host.calls()]) + result.stdout + result.stderr
    assert "SESAME" not in seen
    if step != "finish" or closed == host.export:
        assert result.returncode != 0 and result.stderr


def test_a_look_at_the_memories_needs_a_terminal(host: Host) -> None:
    result = host.run("look", typed="1\n")
    assert result.returncode == 1 and "Terminal" in result.stderr
    assert not [call for call in host.calls() if call["args"][0] == "run"]


def test_another_word_shows_the_steps(host: Host) -> None:
    result = host.run("start")
    assert "Use: ./raven-import" in result.stdout and host.calls() == []


@pytest.mark.parametrize("step", ["list", "fill", "two", "rest", "again"])
def test_without_the_settings_nothing_starts(host: Host, step: str) -> None:
    """Docker would make a folder in place of the file."""
    (host.project / ".env").unlink()
    result = host.run(step, typed=f"{host.export}\n{PASSWORD}\nall\n")
    assert result.returncode == 1 and ".env.sample" in result.stderr and "SESAME" not in result.stderr
    assert not [call for call in host.calls() if call["args"][0] == "run"]


def test_the_reading_needs_the_folder_of_the_owner(host: Host) -> None:
    (host.project / "me").rmdir()
    result = host.run("two")
    assert result.returncode == 1 and "There is no me/" in result.stderr and not host.calls()
