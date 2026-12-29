"""`./raven backup` and `./raven restore`, on a Mac and on Linux. The fake `docker` runs the real program of the backup on
a folder in place of the volume, and knows if the bot runs, is paused, or is gone."""

import json
import os
import pty
import shutil
import signal
import subprocess
import sys
import time
from collections.abc import Callable, Iterator
from pathlib import Path

import pytest

ROOT = Path(__file__).parents[2]
PASSWORD = "pä ss\\n %s 'OPENSESAME"
ENV = "RAVEN_TELEGRAM_TOKEN=12:MADE-UP\n"
FAKE = f"""#!{sys.executable}
import json, os, runpy, sys, time
from pathlib import Path
home, args = Path(os.environ["HOME"]), sys.argv[1:]
volumes = {{"raven-data": home / "data", "raven-agent": home / "agent"}}
with open(home / "calls", "a") as calls:
    print(json.dumps({{"args": args, "env": dict(os.environ)}}), file=calls)
its = {{"raven": home / "bot", "raven-agent": home / "agent is"}}
def state_of(name):
    return its[name].read_text() if name in its and its[name].exists() else ""
match args:
    case ["inspect", *_, name]:
        if not (state := state_of(name)):
            sys.exit(1)
        print(str(state == "paused" if "Paused" in args[2] else True).lower())
    case ["pause" | "unpause" as to, name]:
        if (state := state_of(name)) != {{"pause": "running", "unpause": "paused"}}[to]:
            sys.exit(f"it is {{state or 'gone'}}")
        its[name].write_text({{"pause": "paused", "unpause": "running"}}[to])
    case ["volume", "inspect", "raven-data" | "raven-agent" as name]:
        sys.exit(0 if volumes[name].exists() else 1)
    case ["volume", "inspect", "raven-traces"]:
        sys.exit(0 if (home / "traces").exists() else 1)
    case ["compose", *_, "rm", "--stop", "--force", "mlflow", "trace-page"]:
        pass
    case ["volume", "rm", "raven-traces"]:
        (home / "traces").unlink()
    case ["build", *_]:
        pass
    case ["run", *_]:
        step = args[-1]
        for name, path in its.items():
            (home / f"{{path.name}} during {{step}}").write_text(state_of(name))
        if (home / f"{{step}} takes long").exists():
            (home / "it began").touch()
            time.sleep(3)
        if (home / f"{{step}} fails").exists():
            sys.exit("It failed.")
        if (home / f"{{step}} is cut off").exists():
            os.write(1, b"raven-backup 1 half of")
            sys.exit(0)
        for name, path in volumes.items():
            if any(each.startswith(f"type=volume,src={{name}},dst=/app/{{path.name}}") for each in args):
                path.mkdir(exist_ok=True)
        import raven.cli
        raven.cli.ROOT = home
        sys.argv = ["backup", step]
        runpy.run_module("raven_import.backup", run_name="__main__")
    case _:
        sys.exit("an unknown call")
"""


class Host:
    """A host that has run Raven, with everything in folders of the test."""

    def __init__(self, folder: Path, shell: str, system: str) -> None:
        self.shell = shell
        self.home, self.project, programs = folder / "home", folder / "project", folder / "programs"
        for each in (self.home, self.project, programs):
            each.mkdir(parents=True)
        shutil.copy(ROOT / "raven", self.project)
        for name, program in (("docker", FAKE), ("uname", f"#!/bin/sh\necho {system}\n")):
            (programs / name).write_text(program)
            (programs / name).chmod(0o755)
        self.env = {
            "PATH": f"{programs}:/usr/bin:/bin",
            "HOME": str(self.home),
            "PYTHONPATH": os.pathsep.join(path for path in sys.path if path),
            "PYTHONDONTWRITEBYTECODE": "1",
        }
        self.data, self.agent = self.home / "data", self.home / "agent"

    def fill(self, word: str) -> None:
        (self.project / ".env").write_text(ENV + word)
        (self.project / "me").mkdir()
        (self.project / "me/voice.md").write_text(word)
        (self.data / "chats").mkdir(parents=True)
        (self.data / "app.json").write_text(word)
        (self.data / f"chats/{word}").touch()
        (self.data / "version").write_text("1\n")
        (self.agent / "config").mkdir(parents=True)
        (self.agent / f"config/{word}").write_text(word)

    def bot(self, state: str) -> None:
        """The bot and the agent."""
        for name in ("bot", "agent is"):
            (self.home / name).write_text(state)

    def bot_is(self, step: str = "") -> str:
        """Now, or as a step began. The agent is always the same."""
        paths = [self.home / (f"{name} during {step}" if step else name) for name in ("bot", "agent is")]
        [state] = {path.read_text() if path.exists() else "gone" for path in paths}
        return state

    def when(self, step: str, what: str) -> None:
        (self.home / f"{step} {what}").touch()

    def command(self, *arguments: str) -> list[str | Path]:
        return [self.shell, self.project / "raven", *arguments]

    def run(self, *arguments: str, typed: tuple[str, ...], folder: Path | None = None) -> tuple[int, str]:
        done = subprocess.run(
            self.command(*arguments),
            cwd=folder or "/",
            check=False,
            capture_output=True,
            text=True,
            input="".join(f"{line}\n" for line in typed),
            env=self.env,
        )
        assert "SESAME" not in done.stdout + done.stderr
        return done.returncode, done.stdout + done.stderr

    def backup(self, *typed: str) -> tuple[int, str]:
        return self.run("backup", typed=typed or (PASSWORD, PASSWORD))

    def calls(self) -> list[str]:
        """What `docker` was asked for. `inspect` only looks."""
        lines = (self.home / "calls").read_text().splitlines() if (self.home / "calls").exists() else []
        args = [json.loads(line)["args"] for line in lines]
        return [f"{each[0]} {each[-1]}" if each[0] == "run" else each[0] for each in args if "inspect" not in each]

    def files(self) -> dict[str, str]:
        """All that a backup has, by the name."""
        places = [
            self.project / ".env",
            *(self.project / "me").rglob("*"),
            *self.data.rglob("*"),
            *self.agent.rglob("*"),
        ]
        return {
            str(path.relative_to(self.project if path.is_relative_to(self.project) else self.home)): path.read_text()
            for path in places
            if path.is_file() and path.name != "run.lock"
        }

    def backups(self) -> list[Path]:
        """Every file beside those of the project, so also what an attempt left."""
        return [path for path in self.project.iterdir() if path.name not in {"raven", ".env", "me"}]


@pytest.fixture(autouse=True)
def ctrl_c_counts() -> Iterator[None]:
    """A test in the background has this signal turned off, and so would the script that it starts."""
    before = signal.signal(signal.SIGINT, signal.default_int_handler)
    yield
    signal.signal(signal.SIGINT, before)


LINUX = ("/bin/dash", "Linux")  # Debian's shell, which knows less than the one of a Mac.
BOTH = pytest.mark.parametrize("empty", [("/bin/sh", "Darwin"), LINUX], ids=["mac", "linux"], indirect=True)


@pytest.fixture
def empty(tmp_path: Path, request: pytest.FixtureRequest) -> Host:
    """A new host, with only the code. It is on Linux, if the test isn't for `BOTH`."""
    shell, system = getattr(request, "param", LINUX)
    if not Path(shell).exists():
        pytest.skip(f"needs {shell}")
    return Host(tmp_path / "empty host", shell, system)


@pytest.fixture
def host(tmp_path: Path, empty: Host) -> Host:
    host = Host(tmp_path / "a host", empty.shell, "Darwin" if empty.shell == "/bin/sh" else "Linux")
    host.fill("PRIVATE")
    host.bot("running")
    return host


@pytest.fixture(scope="session")
def backup(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """The backup of a host like `host`."""
    host = Host(tmp_path_factory.mktemp("backup"), *LINUX)
    host.fill("PRIVATE")
    assert host.backup()[0] == 0
    return host.backups()[0]


@BOTH
def test_everything_comes_back_on_another_host(host: Host, empty: Host) -> None:
    before = host.files()
    code, said = host.backup()
    assert code == 0, said
    [backup] = host.backups()
    assert backup.name in said and backup.stat().st_mode & 0o777 == 0o600
    assert host.bot_is("save") == "paused" and host.bot_is("open") == host.bot_is() == "running"
    assert host.files() == before and b"PRIVATE" not in backup.read_bytes()

    shutil.copy(backup, empty.home / "a backup")
    code, said = empty.run("restore", "a backup", typed=(PASSWORD,), folder=empty.home)
    assert code == 0, said
    assert "gone for good" not in said and "old one must stay off" in said and "./raven start" in said
    assert empty.files() == before and (empty.project / ".env").stat().st_mode & 0o777 == 0o600
    assert empty.backups() == [] and empty.calls() == ["build", "run open", "run fill"]


def test_the_password_is_in_no_argument_no_environment_and_no_file(host: Host) -> None:
    host.backup()
    host.bot("")
    host.run("restore", str(host.backups()[0]), typed=(PASSWORD, "yes"))
    assert host.calls()[-1] == "run fill"
    calls = (host.home / "calls").read_text()
    assert "SESAME" not in calls and "MADE-UP" not in calls
    places = [path for top in (host.home, host.project) for path in top.rglob("*") if path.is_file()]
    assert [path for path in places if b"SESAME" in path.read_bytes()] == []


def test_only_the_settings_of_the_owner_are_in_a_backup(host: Host, empty: Host) -> None:
    """`./raven start` makes the files for the other containers again, and one of them can have the token of Claude."""
    made = [".env.bot", ".env.proxy", ".env.proxy.yaml"]
    for name in made:
        (host.project / name).write_text("MADE-UP-TOKEN")
    host.backup()
    [backup] = [each for each in host.backups() if each.name not in made]
    assert empty.run("restore", str(backup), typed=(PASSWORD,))[0] == 0
    assert (empty.project / ".env").exists() and empty.backups() == []


def test_the_agent_falls_asleep_after_the_bot_and_wakes_up_before_it(host: Host) -> None:
    """Else it could miss something that the bot already has from it."""
    host.backup()
    calls = [json.loads(line)["args"] for line in (host.home / "calls").read_text().splitlines()]
    assert [each for each in calls if "pause" in each[0]] == [
        ["pause", "raven"],
        ["pause", "raven-agent"],
        ["unpause", "raven-agent"],
        ["unpause", "raven"],
    ]


def test_without_an_agent_there_is_a_backup_too(host: Host) -> None:
    (host.home / "agent is").unlink()
    shutil.rmtree(host.agent)
    assert host.backup()[0] == 0 and (host.home / "bot").read_text() == "running"


def test_a_bot_that_is_off_stays_off(host: Host) -> None:
    for name in ("bot", "agent is"):
        (host.home / name).unlink()
    assert host.backup()[0] == 0
    assert host.calls() == ["build", "run save", "run open"]


def test_a_bot_that_a_killed_backup_left_asleep_wakes_up(host: Host) -> None:
    host.bot("paused")
    assert host.backup()[0] == 0 and host.bot_is() == "running"


@pytest.mark.parametrize("wrong", ["save fails", "save is cut off", "open fails"])
def test_after_a_failed_backup_the_bot_runs_and_no_half_file_is_left(host: Host, wrong: str) -> None:
    host.when(*wrong.split(" ", 1))
    code, said = host.backup()
    assert code != 0 and "Your backup" not in said
    assert host.bot_is("save") == "paused" and host.bot_is() == "running" and host.backups() == []


@pytest.mark.parametrize("typed", [(PASSWORD, "another OPENSESAME"), ("",), ("short", "short")])
def test_a_password_that_can_not_be_right_makes_no_backup(host: Host, typed: tuple[str, ...]) -> None:
    code, _ = host.backup(*typed)
    assert code != 0 and host.bot_is() == "running" and host.backups() == []


@BOTH
@pytest.mark.parametrize("sign", [signal.SIGINT, signal.SIGTERM, signal.SIGHUP])
def test_a_stop_in_the_middle_wakes_the_bot(host: Host, sign: signal.Signals) -> None:
    host.when("save", "takes long")
    with subprocess.Popen(
        host.command("backup"), stdin=subprocess.PIPE, env=host.env, start_new_session=True, stderr=subprocess.DEVNULL
    ) as step:
        assert step.stdin
        step.stdin.write(f"{PASSWORD}\n{PASSWORD}\n".encode())
        step.stdin.close()
        until((host.home / "it began").exists)
        assert host.bot_is() == "paused"
        os.killpg(step.pid, sign)  # As Ctrl-C and a closed window do: all programs get it.
        assert step.wait(10) != 0
    assert host.bot_is() == "running" and host.backups() == []


@BOTH
@pytest.mark.parametrize("ends", ["typed", "with Ctrl-C"])
def test_a_terminal_never_shows_the_password_and_shows_the_rest_again(host: Host, ends: str) -> None:
    terminal, its = pty.openpty()
    # A shell as the owner has one, which lives longer than the script. It opens the terminal itself, so that it is its
    # own and Ctrl-C reaches it. A fork of the test could hang.
    around = 'exec <"$0" >"$0" 2>&1; stty -a; echo "[1]"; trap : INT; "$@"; echo "[code $?]"; stty -a; echo "[2]"'
    shell = subprocess.Popen(
        ["/bin/sh", "-c", around, os.ttyname(its), *host.command("backup")], env=host.env, start_new_session=True
    )
    before = read_until(terminal, "[1]").removesuffix("[1]")
    seen = read_until(terminal, "file.")
    if ends == "typed":
        os.write(terminal, f"{PASSWORD}\n".encode())
        seen += read_until(terminal, "again:")
        os.write(terminal, f"{PASSWORD}\n".encode())
    else:
        os.write(terminal, PASSWORD.encode() + b"\x03")
    seen += read_until(terminal, "]")
    after = read_until(terminal, "[2]")
    os.close(terminal)  # First, because a Mac lets the shell end only when all that it wrote is read.
    os.close(its)
    shell.wait(20)
    assert "SESAME" not in seen + after and ("[code 0]" in seen) == ("Your backup" in seen) == (ends == "typed")
    assert after.split() == [*before.split(), "[2]"]


def test_a_restore_takes_the_place_of_other_data_only_after_a_yes(host: Host, empty: Host, backup: Path) -> None:
    empty.fill("OTHER")
    before = empty.files()
    for typed in ((PASSWORD, ""), (PASSWORD, "y"), (PASSWORD,)):
        code, said = empty.run("restore", str(backup), typed=typed)
        assert code != 0 and "gone for good" in said and "Nothing has changed" in said
        assert empty.files() == before and empty.backups() == []
    assert "run fill" not in empty.calls()
    code, said = empty.run("restore", str(backup), typed=(PASSWORD, "yes"))
    assert code == 0 and empty.files() == host.files()


@pytest.mark.parametrize("there", [".env", "me", "data", "agent"])
def test_each_part_that_is_there_counts_as_data(empty: Host, backup: Path, there: str) -> None:
    empty.fill("OTHER")
    for name, path in (
        *((".env", empty.project / ".env"), ("me", empty.project / "me")),
        *(("data", empty.data), ("agent", empty.agent)),
    ):
        if name != there:
            shutil.rmtree(path) if path.is_dir() else path.unlink()
    assert "gone for good" in empty.run("restore", str(backup), typed=(PASSWORD,))[1]


def test_a_wrong_file_or_password_changes_nothing_and_asks_nothing(empty: Host, backup: Path) -> None:
    empty.fill("OTHER")
    before = empty.files()
    cut = empty.home / "cut"
    cut.write_bytes(backup.read_bytes()[:-1])
    for file, password in ((backup, "another OPENSESAME"), (cut, PASSWORD), (empty.home / "none", PASSWORD)):
        code, said = empty.run("restore", str(file), typed=(password, "yes"))
        assert code != 0 and "gone for good" not in said and empty.files() == before and empty.backups() == []
    assert "Use: ./raven restore" in empty.run("restore", typed=())[1]


def test_a_backup_has_no_traces_and_a_restore_deletes_those_that_are_there(host: Host, empty: Host) -> None:
    """The bot of the backup doesn't know what had to go from them since then."""
    (host.home / "traces").write_text("TRACE")
    assert host.backup()[0] == 0
    assert (host.home / "traces").exists()
    assert not [line for line in (host.home / "calls").read_text().splitlines() if "raven-traces" in line]
    [file] = host.backups()
    empty.fill("OTHER")
    (empty.home / "traces").touch()
    assert empty.run("restore", str(file), typed=(PASSWORD, ""))[0] != 0
    assert (empty.home / "traces").exists()  # Nothing has changed without a yes.
    assert empty.run("restore", str(file), typed=(PASSWORD, "yes"))[0] == 0
    assert not (empty.home / "traces").exists()


def test_a_restore_that_stops_in_the_middle_says_to_do_it_again(empty: Host, backup: Path) -> None:
    empty.when("fill", "fails")
    code, said = empty.run("restore", str(backup), typed=(PASSWORD,))
    assert code != 0 and "again" in said and empty.backups() == [] and not (empty.project / ".env").exists()


def test_nothing_is_restored_under_a_bot_that_runs(host: Host, backup: Path) -> None:
    for name in ("bot", "agent is"):  # Also if only one of the two runs.
        code, said = host.run("restore", str(backup), typed=(PASSWORD, "yes"))
        assert code != 0 and "./raven stop" in said and "run fill" not in host.calls()
        (host.home / name).unlink()


def until(happens: Callable[[], bool]) -> None:
    for _ in range(200):
        if happens():
            return
        time.sleep(0.05)
    raise AssertionError("it never happened")


def read_until(terminal: int, word: str) -> str:
    seen = b""
    while not seen.decode(errors="replace").endswith(word):  # One by one, so that nothing after it is lost.
        seen += os.read(terminal, 1)
    return seen.decode(errors="replace")
