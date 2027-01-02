"""The `raven` script on a Mac and on Linux, with fake `docker`, `launchctl` and `chown` programs that record how they are
called."""

import os
import plistlib
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

SCRIPT = Path(__file__).parents[3] / "raven"
COMPOSE = "docker compose -p raven -f docker/compose.yaml "
FAKE = f"""#!{sys.executable}
import os, sys
from pathlib import Path
home = Path(os.environ["HOME"])
with open(home / "calls", "a") as calls:
    print(Path(sys.argv[0]).name, *sys.argv[1:], file=calls)
if "build" in sys.argv:
    (home / "owner").write_text(os.environ["RAVEN_UID"])
    if sys.argv[-1] == "build" and (home / "broken-build").exists():
        sys.exit("no internet")
if sys.argv[1:] == ["volume", "inspect", "raven-traces"] and not (home / "traces").exists():
    sys.exit(1)
if sys.argv[1:] == ["volume", "rm", "raven-traces"]:
    (home / "traces").unlink()
if sys.argv[1] == "version":
    print((home / "version").read_text() if (home / "version").exists() else "28.0.0")
if "up" in sys.argv:
    (home / "profiles").write_text(os.environ["COMPOSE_PROFILES"])
if "check" in sys.argv:
    if (home / "wrong-setting").exists():
        sys.exit("RAVEN_DIGEST must be ...")
    print("off" if (home / "traces-off").exists() else "on")
"""
NO_MLFLOW = "rm --stop --force mlflow trace-page"
VERSION = "docker version -f {{.Server.Version}}"
CHECK = "run --rm -T check"
BEFORE = [VERSION, COMPOSE + "build bot", COMPOSE + CHECK]  # Of each start.
STOP = [COMPOSE + "down", "docker volume rm --force raven-settings"]


class Host:
    """A temporary project folder and home folder. The real `docker` is not in PATH, and `launchctl` is a fake."""

    def __init__(self, folder: Path, shell: str) -> None:
        self.shell = shell
        self.home, self.project, programs = folder / "home", folder / "project", folder / "programs"
        for each in (self.home, self.project, programs):
            each.mkdir()
        shutil.copy(SCRIPT, self.project)
        (self.project / ".env").touch(mode=0)  # The script can't read it, and needs none of it.
        self.programs = programs
        for name in ("docker", "launchctl", "chown"):
            self.has(name, FAKE)
        self.path = f"{programs}:/usr/bin:/bin"
        self.is_a("Darwin", account=501)
        self.plist = self.home / "Library/LaunchAgents/local.raven.awake.plist"

    def has(self, name: str, program: str) -> None:
        (self.programs / name).write_text(program)
        (self.programs / name).chmod(0o755)

    def is_a(self, system: str, account: int) -> None:
        self.has("uname", f"#!/bin/sh\necho {system}\n")
        self.has("id", f"#!/bin/sh\necho {account}\n")

    def run(self, *arguments: str, output: int = subprocess.PIPE) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [self.shell, self.project / SCRIPT.name, *arguments],
            cwd="/",
            check=False,
            stdout=output,
            stderr=subprocess.PIPE,
            text=True,
            env={"PATH": self.path, "HOME": str(self.home), "TMPDIR": str(self.home)},
        )

    def lines(self, program: str = "") -> list[str]:
        path = self.home / "calls"
        return [line for line in (path.read_text().splitlines() if path.exists() else []) if line.startswith(program)]


@pytest.fixture
def host(tmp_path: Path, request: pytest.FixtureRequest) -> Host:
    """With Debian's shell, which knows less than the one of a Mac, if the test names no other."""
    shell = getattr(request, "param", "/bin/dash")
    if not Path(shell).exists():
        pytest.skip(f"needs {shell}")
    return Host(tmp_path, shell)


@pytest.mark.parametrize("host", ["/bin/sh", "/bin/dash"], indirect=True)
def test_start_makes_new_containers_and_networks_and_installs_the_helper(host: Host) -> None:
    """A network that an older Docker made could still be open to the agent. Only `down` takes it away."""
    (host.home / "traces").touch()
    result = host.run("start")
    assert result.returncode == 0, result.stderr
    assert host.lines("docker") == [*BEFORE, COMPOSE + "build", COMPOSE + "down", COMPOSE + "up -d"]
    # MLflow starts by itself, and keeps the traces.
    assert "http://localhost:5151" in result.stdout and (host.home / "profiles").read_text() == "traces"
    assert (host.home / "owner").read_text() == "1000" and host.lines("chown") == []
    assert host.lines("launchctl")[-1].endswith(str(host.plist))
    helper = plistlib.loads(host.plist.read_bytes())
    assert helper["Label"] == "local.raven.awake" and helper["RunAtLoad"] and helper["KeepAlive"]
    assert "caffeinate -i docker wait raven " in helper["ProgramArguments"][2]


@pytest.mark.parametrize(("account", "in_the_image"), [(1001, "1001"), (0, "1000")])
def test_on_linux_the_container_can_read_the_settings_whoever_starts_it(
    host: Host, account: int, in_the_image: str
) -> None:
    """There, a container sees the real owner of a file, and only that account can open `.env`."""
    host.is_a("Linux", account)
    assert host.run("start").returncode == 0
    assert (host.home / "owner").read_text() == in_the_image
    # Nothing in the container runs as root. So root gives the files to the account in it.
    assert host.lines("chown") == (["chown -R 1000 .env me"] if account == 0 else [])


def test_mlflow_goes_with_all_traces_when_it_is_off(host: Host) -> None:
    """Nothing would delete them any more."""
    for each in ("traces", "traces-off"):
        (host.home / each).touch()
    result = host.run("start")
    assert result.returncode == 0 and "localhost" not in result.stdout
    assert host.lines("docker")[5:7] == [COMPOSE + NO_MLFLOW, "docker volume rm raven-traces"]
    assert not (host.home / "traces").exists() and (host.home / "profiles").read_text() == ""


def test_a_wrong_setting_is_told_and_changes_nothing(host: Host) -> None:
    """What runs goes on, and no trace is lost by a typing error."""
    for each in ("traces", "traces-off", "wrong-setting"):
        (host.home / each).touch()
    result = host.run("start")
    assert result.returncode == 1 and "RAVEN_DIGEST must be" in result.stderr and "Started" not in result.stdout
    assert host.lines("docker") == BEFORE and host.lines("launchctl") == []
    assert (host.home / "traces").exists()


def test_a_build_that_fails_stops_nothing(host: Host) -> None:
    (host.home / "broken-build").touch()
    assert host.run("start").returncode == 1
    assert host.lines("docker") == [*BEFORE, COMPOSE + "build"]


def test_what_keeps_a_mac_awake_runs_only_on_a_mac(host: Host) -> None:
    host.is_a("Linux", account=1000)
    for command in ("start", "status", "stop"):
        result = host.run(command)
        assert result.returncode == 0, result.stderr
        assert "awake" not in result.stdout.casefold() and "login" not in result.stdout
    assert host.lines("launchctl") == [] and not host.plist.exists()
    assert host.lines("docker")[-3:] == [COMPOSE + "ps", *STOP]


@pytest.mark.parametrize("version", ["20.10.24+dfsg1", "26.1.5+dfsg1", "27.5.1", "", "dev"])
def test_start_does_nothing_with_a_docker_that_leaves_the_computer_open_to_the_agent(host: Host, version: str) -> None:
    """Docker 26 and older ignore that a network is isolated, and say nothing."""
    (host.home / "version").write_text(version)
    result = host.run("start")
    assert result.returncode == 1 and "Docker 28 or newer" in result.stderr and version in result.stderr
    assert host.lines() == [VERSION]


@pytest.mark.parametrize("version", ["28.0.0-rc.1", "29.10.2", "100.0.0"])
def test_start_takes_each_docker_from_28_on(host: Host, version: str) -> None:
    (host.home / "version").write_text(version)
    assert host.run("start").returncode == 0


def test_start_does_nothing_without_the_settings(host: Host) -> None:
    (host.project / ".env").unlink()
    result = host.run("start")
    assert result.returncode == 1 and "cp .env.sample .env" in result.stderr
    assert host.lines() == []


def test_only_a_command_that_is_there_ends_well(host: Host) -> None:
    helped, mistyped = host.run(), host.run("strat")
    assert helped.returncode == 0 and "./raven start" in helped.stdout and helped.stderr == ""
    assert mistyped.returncode == 1 and mistyped.stderr == helped.stdout and mistyped.stdout == ""
    assert host.lines() == []


def test_stop_removes_the_helper_and_what_was_made_of_the_settings_and_keeps_the_data(host: Host) -> None:
    host.run("start")
    (host.home / "calls").unlink()
    assert host.run("stop").returncode == 0
    assert host.lines("docker") == STOP
    assert [line.split("/")[-1] for line in host.lines("launchctl")] == ["local.raven.awake"]
    assert not host.plist.exists()


def test_the_log_ends_for_a_program_and_goes_on_in_a_terminal(host: Host) -> None:
    host.run("logs")
    ours, its = os.openpty()
    try:
        host.run("logs", output=its)
    finally:
        os.close(its)
        os.close(ours)
    assert host.lines("docker") == [COMPOSE + "logs --tail 50", COMPOSE + "logs --tail 50 --follow"]
