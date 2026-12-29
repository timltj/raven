"""The `raven` script on a Mac and on Linux, with fake `docker`, `launchctl` and `chown` programs that record how they are
called."""

import json
import os
import plistlib
import shutil
import subprocess
import sys
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest
import yaml  # type: ignore[import-untyped]

from raven.settings import OF_CLAUDE, SETTINGS, settings_from
from raven_agent.settings import AgentSettings, read_settings

SCRIPT = Path(__file__).parents[3] / "raven"
COMPOSE = "docker compose -p raven -f container/compose.yaml "
LOGIN = "RAVEN_CLAUDE_TOKEN=MADE-UP-TOO\n"
ABOUT = "RAVEN_NAME=Theo\nRAVEN_PRONOUNS=he/him\nRAVEN_TIME_ZONE=Australia/Perth\n"
ENV = f"RAVEN_TELEGRAM_TOKEN=12:MADE-UP\n{LOGIN}{ABOUT}#RAVEN_CLAUDE_API_KEY=OLD\n"
ITS_FILES = (".env.bot", ".env.proxy", ".env.proxy.yaml")
OLD = ["docker volume rm raven-exchange", "docker image rm raven-runner:local"]  # Of an older Raven.
FAKE = f"""#!{sys.executable}
import json, os, sys
from pathlib import Path
home = Path(os.environ["HOME"])
with open(home / "calls", "a") as calls:
    print(Path(sys.argv[0]).name, *sys.argv[1:], file=calls)
if "build" in sys.argv:
    (home / "owner").write_text(os.environ["RAVEN_UID"])
if sys.argv[1:] == ["volume", "inspect", "raven-traces"] and not (home / "traces").exists():
    sys.exit(1)
if sys.argv[1:] == ["volume", "rm", "raven-traces"]:
    if (home / "in-use").exists():
        sys.exit("in use")
    (home / "traces").unlink()
if sys.argv[1] == "inspect":
    print(str((home / "old-bot-runs").exists()).lower())
if "up" in sys.argv:
    (home / "profiles").write_text(os.environ["COMPOSE_PROFILES"])
    (home / "whole").write_text(os.environ.get("RAVEN_ENV", ""))
    (home / "environment").write_text(json.dumps({{name: value for name, value in os.environ.items() if name[:6] == "RAVEN_"}}))
if "check" in sys.argv:
    (home / "checked").write_text(os.environ["RAVEN_ENV"])
if "check" in sys.argv and (home / "wrong-setting").exists():
    sys.exit("RAVEN_DIGEST must be ...")
"""
NO_MLFLOW = "rm --stop --force mlflow trace-page"
CHECK = "run --rm --no-deps -T bot raven check"
LOOK = "docker inspect -f {{.State.Running}} chat-assistant"  # At the bot before this one.


class Host:
    """A temporary project folder and home folder. The real `docker` is not in PATH, and `launchctl` is a fake."""

    def __init__(self, folder: Path, shell: str) -> None:
        self.shell = shell
        self.home, self.project, programs = folder / "home", folder / "project", folder / "programs"
        for each in (self.home, self.project, programs):
            each.mkdir()
        shutil.copy(SCRIPT, self.project)
        (self.project / "container").mkdir()
        shutil.copy(SCRIPT.parent / "container/envoy.yaml", self.project / "container")
        (self.project / ".env").write_text(ENV)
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

    def environment(self) -> dict[str, str]:
        """What Compose got at the start, for the agent."""
        its: dict[str, str] = json.loads((self.home / "environment").read_text())
        return {name: value for name, value in its.items() if name != "RAVEN_UID"}

    def agent(self) -> AgentSettings:
        return read_settings(self.environment())  # It refuses each one that isn't its own.

    def lines(self, program: str = "") -> list[str]:
        path = self.home / "calls"
        return [line for line in (path.read_text().splitlines() if path.exists() else []) if line.startswith(program)]


@pytest.fixture(params=["/bin/sh", "/bin/dash"])  # Debian's shell is dash, and it knows less than the one of a Mac.
def host(tmp_path: Path, request: pytest.FixtureRequest) -> Host:
    if not Path(request.param).exists():
        pytest.skip(f"needs {request.param}")
    return Host(tmp_path, request.param)


def test_start_makes_a_new_container_and_installs_the_helper(host: Host) -> None:
    result = host.run("start")
    assert result.returncode == 0, result.stderr
    assert host.lines("docker") == [
        LOOK,
        *(COMPOSE + each for each in ("build", CHECK)),
        COMPOSE + "up -d --force-recreate --remove-orphans",  # An older Raven had one more container.
        *OLD,
    ]
    assert host.lines("launchctl")[-1].endswith(str(host.plist))
    helper = plistlib.loads(host.plist.read_bytes())
    assert helper["Label"] == "local.raven.awake" and helper["RunAtLoad"] and helper["KeepAlive"]
    assert "caffeinate -i docker wait raven " in helper["ProgramArguments"][2]


@pytest.mark.parametrize(
    ("system", "account", "in_the_image"),
    [("Darwin", 501, "1000"), ("Linux", 1000, "1000"), ("Linux", 1001, "1001"), ("Linux", 0, "1000")],
)
def test_the_container_can_read_the_settings_whoever_starts_it(
    host: Host, system: str, account: int, in_the_image: str
) -> None:
    """On Linux, a container sees the real owner of a file, and only that account can open `.env`."""
    host.is_a(system, account)
    assert host.run("start").returncode == 0
    assert (host.home / "owner").read_text() == in_the_image
    # Nothing in the container runs as root. So root gives the files to the account in it.
    its = ["-R 1000 .env me", *(f"1000 {name}.new" for name in ITS_FILES)]
    assert host.lines("chown") == ([f"chown {each}" for each in its] if account == 0 else [])


@pytest.mark.parametrize("line", ["RAVEN_TRACES=off\n", " RAVEN_TRACES = OFF \r\n"])
def test_mlflow_goes_with_all_traces_when_it_is_off(host: Host, line: str) -> None:
    """Nothing would delete them any more."""
    text = ENV + line
    assert not settings_from(text).traces
    (host.project / ".env").write_text(text, newline="")
    (host.home / "traces").touch()
    result = host.run("start")
    assert result.returncode == 0 and "localhost" not in result.stdout
    assert host.lines("docker")[4:6] == [COMPOSE + NO_MLFLOW, "docker volume rm raven-traces"]
    assert not (host.home / "traces").exists() and (host.home / "profiles").read_text() == ""


@pytest.mark.parametrize("wrong", ["wrong-setting", "in-use"])
def test_no_trace_is_lost_by_a_typing_error_or_left_without_a_word(host: Host, wrong: str) -> None:
    (host.project / ".env").write_text(ENV + "RAVEN_TRACES=off\n")
    for each in ("traces", wrong):
        (host.home / each).touch()
    result = host.run("start")
    assert result.returncode == 1 and (host.home / "traces").exists() and "Started" not in result.stdout
    assert ("couldn't delete the traces" in result.stderr) == (wrong == "in-use")


@pytest.mark.parametrize(
    "line",
    [
        "",
        "RAVEN_TRACES=\n",
        "RAVEN_TRACES=on\n",
        " RAVEN_TRACES = ON \r\n",
        "#RAVEN_TRACES=off\n",
        "TRACES=off\n",
    ],
)
def test_mlflow_starts_by_itself_unless_it_is_off(host: Host, line: str) -> None:
    text = ENV + line
    assert settings_from(text).traces
    (host.project / ".env").write_text(text, newline="")
    (host.home / "traces").touch()
    assert "http://localhost:5151" in host.run("start").stdout
    assert (
        not [each for each in host.lines("docker") if "rm" in each.split() and each not in OLD]
        and (host.home / "profiles").read_text() == "traces"
    )


def _for_the_bot(host: Host) -> str:
    path = host.project / ".env.bot"
    assert path.stat().st_mode & 0o777 == 0o600
    return path.read_text(encoding="utf-8")


@pytest.mark.parametrize("login", [LOGIN, " RAVEN_CLAUDE_API_KEY = MADE-UP-TOO \r\n"])
def test_the_bot_gets_all_of_its_settings_and_never_the_login_of_claude(host: Host, login: str) -> None:
    own = "RAVEN_QUIET_SECONDS=9\n RAVEN_MESSAGES_KEPT = 50 \r\nRAVEN_DIGEST=off\nRAVEN_NIGHT=22-7\nRAVEN_LOG=INFO\n"
    text = ENV.replace(LOGIN, login) + own + "RAVEN_TRACES=off\nRAVEN_SITES=example.org\nRAVEN_MODEL=claude-old\n"
    (host.project / ".env").write_text(text, newline="")
    result = host.run("start")
    assert result.returncode == 0, result.stderr
    given = _for_the_bot(host)
    assert "MADE-UP-TOO" not in given and "CLAUDE" not in given
    names = {line.partition("=")[0].removeprefix("RAVEN_") for line in given.splitlines()}
    assert names == {each.short for each in SETTINGS} - {
        *OF_CLAUDE,
        "SITES",
    }  # A new setting needs a line in the script.
    whole = settings_from(text)
    assert settings_from(given, for_bot=True) == replace(whole, claude_token="", claude_api_key="")
    # Only the short check of the settings has the whole file.
    assert ((host.home / "checked").read_text(), (host.home / "whole").read_text()) == ("../.env", "")
    assert "MADE-UP" not in "".join(host.lines()) + result.stdout + result.stderr


def test_an_empty_line_for_the_bot_means_the_default(host: Host) -> None:
    assert host.run("start").returncode == 0
    assert settings_from(_for_the_bot(host), for_bot=True) == replace(settings_from(ENV), claude_token="")


@pytest.mark.parametrize("beginning", ["", "\ufeff"])
def test_the_agent_starts_with_its_own_lines_of_the_settings_and_no_other(host: Host, beginning: str) -> None:
    text = beginning + "RAVEN_NAME = Theo\r\n" + ENV.replace("RAVEN_NAME=Theo\n", "")
    (host.project / ".env").write_text(text, newline="")
    result = host.run("start")
    assert result.returncode == 0, result.stderr
    assert "MADE-UP" not in str(host.environment())
    settings = host.agent()
    assert (settings.name, settings.login, settings.sites) == ("Theo", "plan", ())
    assert "MADE-UP" not in "".join(host.lines()) + result.stdout + result.stderr


@pytest.mark.parametrize(
    "name", ["O'Neill", "D’Arcy", "Ana-Lucía de la Cruz", "Þóra", "Зоя", "ليلى", "さくら", "प्रिया"]
)
def test_the_agent_and_the_bot_get_each_name_as_the_owner_writes_it(host: Host, name: str) -> None:
    text = ENV.replace("RAVEN_NAME=Theo", f"  RAVEN_NAME = {name}\r")
    (host.project / ".env").write_text(text, encoding="utf-8", newline="")
    assert host.run("start").returncode == 0
    bot = settings_from(_for_the_bot(host), for_bot=True)
    assert host.agent().name == bot.name == settings_from(text).name == name.strip()


def _proxy(host: Host) -> tuple[str, dict[str, Any]]:
    """Its login, and its settings as Envoy reads them."""
    login, its = host.project / ".env.proxy", host.project / ".env.proxy.yaml"
    assert login.stat().st_mode & 0o777 == its.stat().st_mode & 0o777 == 0o600
    return login.read_text(), yaml.safe_load(its.read_text())


def _find(settings: Any, name: str) -> list[Any]:
    """All values with this name, however deep."""
    if isinstance(settings, dict):
        here = [settings[name]] if name in settings else []
        return here + [each for value in settings.values() for each in _find(value, name)]
    return [each for value in settings for each in _find(value, name)] if isinstance(settings, list) else []


@pytest.mark.parametrize(
    ("line", "login", "header", "kind"),
    [
        ("RAVEN_CLAUDE_TOKEN=MADE-UP-TOO\n", "Bearer MADE-UP-TOO", "authorization", "plan"),
        (" RAVEN_CLAUDE_API_KEY = MADE-UP-TOO \r\n", "MADE-UP-TOO", "x-api-key", "key"),
    ],
)
def test_only_the_proxy_gets_the_login_of_claude(host: Host, line: str, login: str, header: str, kind: str) -> None:
    text = ENV.replace(LOGIN, line).replace("#RAVEN_CLAUDE_API_KEY=OLD\n", "")
    (host.project / ".env").write_text(text, newline="")
    result = host.run("start")
    assert result.returncode == 0, result.stderr
    given, settings = _proxy(host)
    assert given == login and _find(settings, "header") == [header]
    assert "MADE-UP" not in str(settings) and "12:MADE-UP" not in given
    assert "MADE-UP" not in str(host.environment()) and host.agent().login == kind
    assert "MADE-UP" not in "".join(host.lines()) + result.stdout + result.stderr


@pytest.mark.parametrize(
    ("line", "domains"),
    [
        ("", ["none.invalid:443"]),
        ("RAVEN_SITES=\n", ["none.invalid:443"]),
        ("#RAVEN_SITES=example.org\n", ["none.invalid:443"]),
        ("RAVEN_SITES=example.org\n", ["example.org:443"]),
        (" RAVEN_SITES = example.org, *.example.com \r\n", ["example.org:443", "*.example.com:443"]),
    ],
)
def test_the_proxy_and_the_agent_get_the_sites_of_the_owner(host: Host, line: str, domains: list[str]) -> None:
    text = ENV + line
    settings_from(text)
    (host.project / ".env").write_text(text, newline="")
    assert host.run("start").returncode == 0
    _, settings = _proxy(host)
    assert _find(settings, "domains") == [["*"], *([each] for each in domains), ["*"]]
    [_, *listed, refused] = [each for its in _find(settings, "virtual_hosts") for each in its]
    # The log has only this name, so it must be the one that the owner wrote.
    assert [f"{each['name']}:443" for its in listed for each in its["routes"]] == domains
    assert {each["name"] for each in refused["routes"]} == {"refused"}
    sites = host.agent().sites
    assert [f"{each}:443" for each in sites] == [each for each in domains if each != "none.invalid:443"]


def test_a_wrong_setting_gives_no_container_anything_new(host: Host) -> None:
    (host.home / "wrong-setting").touch()
    assert host.run("start").returncode == 1
    assert not any((host.project / name).exists() for name in ITS_FILES)


def test_what_keeps_a_mac_awake_runs_only_on_a_mac(host: Host) -> None:
    host.is_a("Linux", account=1000)
    for command in ("start", "status", "stop"):
        result = host.run(command)
        assert result.returncode == 0, result.stderr
        assert "awake" not in result.stdout.casefold() and "login" not in result.stdout
    assert host.lines("launchctl") == [] and not host.plist.exists()
    assert host.lines("docker")[-1] == COMPOSE + "down"


def test_start_does_nothing_while_the_bot_before_this_one_runs(host: Host) -> None:
    """Both have the same token, so each would take messages away from the other."""
    (host.home / "old-bot-runs").touch()
    result = host.run("start")
    assert result.returncode == 1 and "docker stop chat-assistant" in result.stderr
    assert host.lines() == [LOOK]


def test_start_does_nothing_without_the_settings(host: Host) -> None:
    (host.project / ".env").unlink()
    result = host.run("start")
    assert result.returncode == 1 and "cp .env.sample .env" in result.stderr
    assert host.lines() == []


def test_a_wrong_setting_is_told_and_what_runs_goes_on(host: Host) -> None:
    (host.home / "wrong-setting").touch()
    result = host.run("start")
    assert result.returncode == 1 and "RAVEN_DIGEST must be" in result.stderr
    assert "Started" not in result.stdout and host.lines("docker")[-1] == COMPOSE + CHECK
    assert host.lines("launchctl") == []


def test_stop_removes_the_helper_and_keeps_the_data(host: Host) -> None:
    host.run("start")
    (host.home / "calls").unlink()
    assert host.run("stop").returncode == 0
    assert host.lines("docker") == [COMPOSE + "down"]
    assert [line.split("/")[-1] for line in host.lines("launchctl")] == ["local.raven.awake"]
    assert not host.plist.exists()


@pytest.mark.parametrize(
    ("arguments", "expected"),
    [
        (["status"], ["ps"]),
        (["logs"], ["logs --tail 50"]),
        (["import"], []),
        ([], []),
    ],
)
def test_a_command_reaches_the_container(host: Host, arguments: list[str], expected: list[str]) -> None:
    result = host.run(*arguments)
    assert host.lines("docker") == [COMPOSE + line for line in expected]
    if not expected:
        assert "Use: ./raven" in result.stdout + result.stderr


def test_the_log_goes_on_in_a_terminal(host: Host) -> None:
    ours, its = os.openpty()
    try:
        host.run("logs", output=its)
    finally:
        os.close(its)
        os.close(ours)
    assert host.lines("docker") == [COMPOSE + "logs --tail 50 --follow"]
