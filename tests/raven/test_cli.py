"""The token stays out of the log, and one long failure is one line."""

import logging
import shutil
import subprocess
import sys
import traceback
from collections.abc import Callable
from pathlib import Path
from typing import Any

import httpx2
import pytest

from raven import cli
from raven.cli import CommandError, only_one_run, quiet_libraries
from raven.telegram.api import (
    TelegramClient,
    TelegramError,
    TelegramNotReached,
    TelegramRejected,
    TelegramUnknown,
)
from tests.raven.world import World, made_up_settings

TOKEN = "123:SECRET-TOKEN"
# The real loop with a time limit of 2 seconds, and with steps of its own.
LOOP = """
import sys, time
from itertools import count
from pathlib import Path
from raven import cli
from raven.telegram.api import TelegramNotReached
from tests.raven.world import made_up_settings
class Bot:
    def __init__(self, **_):
        self.log, self.steps = self, count(1)
    def event(self, event, **_):
        print(event.name, flush=True)
    def step(self, private="PRIVATE"):
        step = next(self.steps)
        {body}
cli.Bot, cli.HANGS_AFTER, cli.RETRY_SECONDS = Bot, 2, 0.5
cli.run(made_up_settings(TELEGRAM_TOKEN="12:PRIVATE"), Path())
"""


def timeout(request: httpx2.Request) -> httpx2.Response:
    raise httpx2.ReadTimeout(f"timeout for {request.url}", request=request)


@pytest.mark.parametrize(
    "answer",
    [
        timeout,
        lambda _: httpx2.Response(200, json={"ok": True, "result": True}),
        lambda _: httpx2.Response(401, json={"ok": False, "error_code": 401, "description": TOKEN}),
        lambda _: httpx2.Response(502, text="<html>"),
    ],
)
def test_the_token_is_not_in_a_log_or_an_error(
    caplog: pytest.LogCaptureFixture, answer: Callable[[httpx2.Request], httpx2.Response]
) -> None:
    caplog.set_level(logging.DEBUG)
    quiet_libraries()
    text = ""
    try:
        TelegramClient(TOKEN, httpx2.MockTransport(answer)).call("getMe")
    except TelegramError as error:
        text = "".join(traceback.format_exception(error))
    assert "SECRET-TOKEN" not in text + caplog.text


def raises(error: type[httpx2.TransportError]) -> Callable[[httpx2.Request], httpx2.Response]:
    def answer(request: httpx2.Request) -> httpx2.Response:
        raise error("x", request=request)

    return answer


@pytest.mark.parametrize(
    ("answer", "means"),
    [
        (lambda _: httpx2.Response(400, json={"ok": False, "error_code": 400}), TelegramRejected),
        (lambda _: httpx2.Response(429, json={"ok": False, "error_code": 429}), TelegramRejected),
        (raises(httpx2.ConnectError), TelegramNotReached),
        (raises(httpx2.ConnectTimeout), TelegramNotReached),
        (raises(httpx2.ReadTimeout), TelegramUnknown),
        (raises(httpx2.WriteTimeout), TelegramUnknown),
        (raises(httpx2.ReadError), TelegramUnknown),
        (raises(httpx2.RemoteProtocolError), TelegramUnknown),
        (lambda _: httpx2.Response(500, json={"ok": False, "error_code": 500}), TelegramUnknown),
        (lambda _: httpx2.Response(200, text="<html>"), TelegramUnknown),
        (lambda _: httpx2.Response(403, text="<html>"), TelegramUnknown),
    ],
)
def test_a_call_counts_as_not_sent_only_if_that_is_sure(
    answer: Callable[[httpx2.Request], httpx2.Response], means: type[TelegramError]
) -> None:
    """After anything else, a message for a person may have arrived."""
    with pytest.raises(TelegramError) as error:
        TelegramClient(TOKEN, httpx2.MockTransport(answer)).call("sendMessage", text="x")
    assert type(error.value) is means


@pytest.mark.parametrize(
    ("says", "about"),
    [
        ("Bad Request: message is not modified: specified new message content and reply markup are", "not_modified"),
        ("Bad Request: message to edit not found", "gone"),
        ("Bad Request: message to delete not found", "gone"),
        ("Bad Request: MESSAGE_ID_INVALID", "gone"),
        ("Bad Request: can't parse HUSH", "other"),
        (None, "other"),
        ({"text": "HUSH"}, "other"),
    ],
)
def test_of_a_refusal_only_its_kind_is_kept_and_never_the_text(says: object, about: str) -> None:
    body = {"ok": False, "error_code": 400, "description": says}
    client = TelegramClient(TOKEN, httpx2.MockTransport(lambda _: httpx2.Response(400, json=body)))
    with pytest.raises(TelegramRejected) as error:
        client.call("editMessageText", text="x")
    assert vars(error.value) == {"code": 400, "about": about}
    assert str(error.value) == "Telegram refused the call (400)"


def test_two_runs_at_once_are_refused(tmp_path: Path) -> None:
    with only_one_run(tmp_path), pytest.raises(CommandError), only_one_run(tmp_path):
        pass


def test_the_settings_are_checked_before_anything_else(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    env = tmp_path / ".env"
    monkeypatch.setattr(cli, "ROOT", tmp_path)
    monkeypatch.setattr(cli, "SETTINGS", env)
    monkeypatch.setattr("sys.argv", ["raven", "check"])
    env.write_text("RAVEN_TELEGRAM_TOKEN=12:MADE-UP\nRAVEN_CLAUDE_TOKEN=MADE-UP\n")
    env.chmod(0o600)
    with pytest.raises(SystemExit, match="RAVEN_TIME_ZONE is missing"):
        cli.main()
    env.write_text(f"{env.read_text()}RAVEN_NAME=Theo\nRAVEN_PRONOUNS=he/him\nRAVEN_TIME_ZONE=UTC\n")
    with pytest.raises(SystemExit) as error:  # Without its texts, the app couldn't start either.
        cli.main()
    assert "me/voice.md" in str(error.value) and "me/facts.md" in str(error.value) and "example/" in str(error.value)
    (tmp_path / "me").mkdir()
    for name in ("voice.md", "facts.md"):
        (tmp_path / "me" / name).write_text("x")
    cli.main()
    # Nothing has started, and Docker can give the agent only a folder that is there.
    assert {str(path.relative_to(tmp_path)) for path in tmp_path.rglob("data*/**")} == {"data", "data/history"}
    assert "do nothing any more" not in capsys.readouterr().err
    (tmp_path / "data/shared").mkdir()
    shutil.rmtree(tmp_path / "me")
    env.write_text(f"{env.read_text()}RAVEN_MODEL=claude-x\n")
    cli.main()  # They were copied already.
    assert "RAVEN_MODEL" in capsys.readouterr().err  # A line of an older version stops nothing.


def run(world: World, monkeypatch: pytest.MonkeyPatch, *steps: BaseException | None) -> list[str]:
    """Run the loop until these steps are over. An error is what a step raises."""
    left = list(steps)

    def step() -> None:
        if (error := left.pop(0)) is not None:
            raise error

    def make(**_: Any) -> Any:
        return world.bot

    monkeypatch.setattr(cli, "Bot", make)
    monkeypatch.setattr("time.sleep", lambda seconds: None)
    monkeypatch.setattr(world.bot, "step", step)
    world.log.clear()
    cli.run(made_up_settings(), world.data)
    return [line.split()[4] for line in world.log]


def test_one_long_failure_is_one_line(world: World, monkeypatch: pytest.MonkeyPatch) -> None:
    fails = TelegramUnknown("x")
    assert run(world, monkeypatch, fails, fails, None, None, KeyboardInterrupt()) == [
        "telegram_fails",
        "telegram_works",
        "app_stopped",
    ]


def test_a_full_disk_is_a_line_and_no_stop(world: World, monkeypatch: pytest.MonkeyPatch) -> None:
    assert run(world, monkeypatch, OSError(), None, KeyboardInterrupt()) == ["write_failed", "app_stopped"]


def test_a_bug_stops_the_app_and_quotes_nothing(world: World, monkeypatch: pytest.MonkeyPatch) -> None:
    with pytest.raises(CommandError) as stopped:
        run(world, monkeypatch, ValueError("PRIVATE"))
    assert "PRIVATE" not in str(stopped.value) + "\n".join(world.log) and world.events("app_crashed")


def test_a_refused_bot_token_stops_the_app(world: World, monkeypatch: pytest.MonkeyPatch) -> None:
    with pytest.raises(CommandError, match="token"):
        run(world, monkeypatch, TelegramRejected(401))
    assert world.events("bot_token_refused")


@pytest.mark.parametrize(("settings", "is_on"), [({}, True), ({"TRACES": "off"}, False), ({"TRACES": "on"}, True)])
def test_each_run_makes_a_trace_unless_the_owner_turned_it_off(
    world: World, monkeypatch: pytest.MonkeyPatch, settings: dict[str, str], is_on: bool
) -> None:
    given = list[object]()
    monkeypatch.setattr(cli, "ToMlflow", lambda: "traces")

    def stop(*, mlflow: object, **_: Any) -> World:
        given.append(mlflow)
        raise KeyboardInterrupt

    monkeypatch.setattr(cli, "Bot", stop)
    with pytest.raises(KeyboardInterrupt):
        cli.run(made_up_settings(**settings), world.data)
    assert given == ["traces" if is_on else None]


def loop(body: str) -> subprocess.CompletedProcess[str]:
    script = LOOP.replace("{body}", body)
    root = Path(__file__).parents[2]
    return subprocess.run(
        [sys.executable, "-c", script], cwd=root, capture_output=True, text=True, timeout=30, check=False
    )


def test_a_loop_that_hangs_ends_the_program_and_says_where() -> None:
    """Then Docker starts it again. See `restart` in `container/compose.yaml`."""
    done = loop("time.sleep(60 if step == 2 else 0)")
    assert done.returncode == 1 and "Timeout" in done.stderr and "in step" in done.stderr
    assert "PRIVATE" not in done.stdout + done.stderr


@pytest.mark.parametrize("outcome", ["pass", "raise TelegramNotReached"])
def test_a_long_time_without_the_internet_or_with_a_slow_claude_is_no_hanging(outcome: str) -> None:
    """Claude works beside the loop, so it only makes many steps. These take longer than the limit in all."""
    done = loop(f"if step > 6: raise KeyboardInterrupt\n        time.sleep(0.5)\n        {outcome}")
    assert (done.returncode, done.stderr) == (0, "") and done.stdout.endswith("app_stopped\n")
