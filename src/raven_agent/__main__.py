"""Run the agent until someone stops it."""

import asyncio
import os
import sys
import traceback
from contextlib import suppress
from datetime import datetime
from functools import partial
from pathlib import Path
from zoneinfo import ZoneInfo

import uvicorn

from raven_agent.conversation import Conversation
from raven_agent.jobs import Jobs
from raven_agent.preferences import Preferences
from raven_agent.sdk import RealSdk
from raven_agent.server import make_app
from raven_agent.settings import WrongSettingsError, read_settings
from raven_agent.side_sessions.correct import correct
from raven_agent.side_sessions.draft import Cards
from raven_agent.side_sessions.learn import learn
from raven_agent.side_sessions.look import look_at
from raven_agent.side_sessions.session import SideSessions
from raven_agent.side_sessions.work import Handler, SideWork
from raven_agent.storage.attachments import Attachments
from raven_agent.storage.memory import MemoryFolder
from raven_interface.attachments import ATTACHMENTS
from raven_interface.trace import CHATS
from raven_interface.work import PORT, CardFor, Correct, Learn, LookAtStickers, Work

FOLDER = Path("/raven")  # The volume of the agent.
LOOKS_AGAIN = 600  # Seconds, until it looks if the copy of the night is due.


async def serve() -> None:
    settings = read_settings(os.environ)
    config = FOLDER / "config"
    config.mkdir(mode=0o700, exist_ok=True)
    # Also for this program: the SDK looks for the files of the sessions there.
    os.environ |= {"CLAUDE_CONFIG_DIR": str(config), "TZ": settings.time_zone}
    attachments = Attachments(Path(ATTACHMENTS))
    sdk = RealSdk(settings, FOLDER, Path(CHATS), attachments)
    zone = ZoneInfo(settings.time_zone)
    memory = MemoryFolder(FOLDER)
    chosen = Preferences(FOLDER / "settings.json", sdk.models, sdk.skills)
    conversation = Conversation(FOLDER / "conversation.json", sdk, chosen, zone, memory)
    side_sessions = SideSessions(sdk, chosen)
    cards = Cards(side_sessions, settings, chosen, Path(CHATS), memory, attachments, lambda: datetime.now(zone))
    handlers: dict[type[Work], Handler] = {
        CardFor: cards,
        Correct: partial(correct, side_sessions, memory, Path(CHATS)),
        Learn: partial(learn, side_sessions, memory, Path(CHATS)),
        LookAtStickers: partial(look_at, side_sessions, attachments),
    }
    side_work = SideWork(conversation.take, handlers)
    app = make_app(Jobs(FOLDER / "jobs", side_work.take), conversation, side_work, chosen, memory, attachments)
    server = uvicorn.Server(
        uvicorn.Config(app, host="0.0.0.0", port=PORT, log_config=None, access_log=False, timeout_graceful_shutdown=1)
    )
    asyncio.get_running_loop().set_exception_handler(
        lambda *_: None
    )  # It would print an error, and that can quote a chat.
    async with asyncio.TaskGroup() as group:  # If the conversation ends with an error, so does the program.
        beside = [
            group.create_task(each)
            for each in (conversation.run(), side_work.run(), _copy_each_night(memory, zone), _get_models(chosen))
        ]
        await server.serve()
        for each in beside:
            each.cancel()


async def _get_models(chosen: Preferences) -> None:
    """So that `/settings` opens at once."""
    with suppress(Exception):  # Then the first look at the page does it.
        await chosen.choices()


async def _copy_each_night(memory: MemoryFolder, zone: ZoneInfo) -> None:
    while True:
        try:
            memory.copy_if_due(datetime.now(zone))
        except OSError:
            pass  # Such as a file that Claude changed meanwhile. The copy of before is still there.
        await asyncio.sleep(LOOKS_AGAIN)


def main() -> None:
    try:
        asyncio.run(serve())
    except WrongSettingsError as error:
        sys.exit(str(error))
    except KeyboardInterrupt:
        pass
    except BaseException as error:
        # Only the types and the places in the code, because the text of an error can quote a chat.
        errors = error.exceptions if isinstance(error, BaseExceptionGroup) else [error]
        for each in errors:
            place = traceback.extract_tb(each.__traceback__)[-1]
            print(f"The agent stopped: {type(each).__name__} at {Path(place.filename).name}:{place.lineno}", flush=True)
        sys.exit(1)


if __name__ == "__main__":
    main()
