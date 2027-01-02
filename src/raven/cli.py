"""The command line: run the app until someone stops it."""

import faulthandler
import fcntl
import logging
import sys
import time
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

from raven.agent.client import AgentClient
from raven.agent.history import FOLDER
from raven.agent.traces.mlflow_exporter import MlflowExporter
from raven.app import Bot
from raven.chats.owner_profile import NoTextsError, read_me
from raven.core import events as E
from raven.core.schema_version import WrongVersionError, check_data, mark_data
from raven.settings import Settings, WrongSettingsError, old_lines, read_settings
from raven.telegram.api import TelegramClient, TelegramError, TelegramRejectedError, TelegramUnknownError

ROOT = Path(__file__).resolve().parents[2]
SETTINGS = ROOT / ".env"
RETRY_SECONDS = 5
# For one step of the loop. Claude works beside the loop, and each call to Telegram gives up by itself, so no internet
# and a slow or long run only make more steps.
HANGS_AFTER = 600


class CommandError(Exception):
    """The app can't run. The text is safe to print."""


def main() -> None:
    """With the word `check`, it only looks at the data and at all that the owner fills in, so it needs the whole `.env`. For the
    agent, it also makes the folder that it can read."""
    quiet_libraries()
    data = ROOT / "data"
    try:
        if sys.argv[1:] == ["check"]:
            read_settings(SETTINGS)
            check_data(data)
            read_me(data, ROOT / "me")
            if text := old_lines(SETTINGS):
                print(text, file=sys.stderr)
            (data / FOLDER).mkdir(mode=0o700, parents=True, exist_ok=True)  # Docker can only give one that is there.
            return
        settings = read_settings(SETTINGS, for_bot=True)
        data.mkdir(exist_ok=True)
        with only_one_run(data):
            mark_data(data)
            run(settings, data)
    except (CommandError, NoTextsError, WrongSettingsError, WrongVersionError) as error:
        sys.exit(str(error))


def quiet_libraries() -> None:
    """At a lower level, these libraries can log URLs, which hold the bot token, and request text."""
    for library in ("httpx2", "httpcore2"):
        logging.getLogger(library).setLevel(logging.WARNING)


def _clock_gap() -> float:
    """It grows by the time that the host slept, once the clock of the container is right again."""
    return time.time() - time.monotonic()


def run(settings: Settings, data: Path) -> None:
    bot = Bot(
        settings=settings,
        telegram=TelegramClient(settings.telegram_token),
        client=AgentClient(),
        data=data,
        me=ROOT / "me",
        clock=time.time,
        write=say,
        say=say,
        mlflow=MlflowExporter() if settings.traces else None,
    )
    failing = None  # The event of the last step, so that one long failure is one line.
    failures = 0  # In a row.
    gap = _clock_gap()
    try:
        while True:
            # If this isn't reached again in time, Python prints the places in the code, without any value, and ends the
            # program, whatever it waits for. Then Docker starts it again.
            faulthandler.dump_traceback_later(HANGS_AFTER, exit=True)
            try:
                bot.step()
                before, gap = gap, _clock_gap()
                if failing is E.TELEGRAM_FAILS:
                    bot.log.event(E.TELEGRAM_WORKS, slept=round(gap - before))
                failing, failures = None, 0
            except (TelegramError, OSError) as error:
                if isinstance(error, TelegramRejectedError) and error.code in (401, 404):
                    bot.log.event(E.BOT_TOKEN_REFUSED)
                    raise CommandError("Telegram does not accept the bot token. Store it again.") from None
                failures += 1
                if failures == 1 and isinstance(error, TelegramUnknownError):
                    continue  # As after a sleep of the host: the connection was dead, and a new one works at once.
                event = E.TELEGRAM_FAILS if isinstance(error, TelegramError) else E.WRITE_FAILED
                if event is not failing:
                    bot.log.event(event, error=error)
                failing = event
                time.sleep(RETRY_SECONDS)
    except KeyboardInterrupt:
        bot.log.event(E.APP_STOPPED)
    except CommandError:
        raise
    except Exception as bug:
        # A normal traceback can quote a chat, so only the event says it.
        bot.log.event(E.APP_CRASHED, error=bug)
        raise CommandError("Stopped because of a bug. The last line of the log says where.") from None
    finally:
        faulthandler.cancel_dump_traceback_later()


def say(line: str) -> None:
    print(line, flush=True)


@contextmanager
def only_one_run(data: Path) -> Iterator[None]:
    with open(data / "run.lock", "w") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise CommandError("The app already runs in another window.") from None
        yield


if __name__ == "__main__":
    main()
