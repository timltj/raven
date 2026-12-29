"""Claude reads each chat for its first memory: one side session for each, the one with which the agent learns once a day
(`raven_agent/side_sessions/learn.py`). It has no tool, and gives back a text. This program writes that text into the volume of the
bot, and the bot gives it to the agent at its first start (`raven/memory/migration.py`).

A side session gets all messages that are stored, which can be many more than the bot keeps. After it, only the latest ones
stay. It starts with an empty memory. If the chat has one from an earlier reading, that one stays until there is a new one.
"""

import asyncio
import shutil
from asyncio import sleep
from collections.abc import Callable
from pathlib import Path
from tempfile import TemporaryDirectory
from time import monotonic

from raven.agent.history import FOLDER, History
from raven.chats.owner_profile import OwnerProfile
from raven.core.clock import MINUTE
from raven.core.storage import write_whole
from raven.settings import Settings
from raven_agent.jobs import Job, StoredJob
from raven_agent.preferences import Preferences
from raven_agent.sdk import RealSdk, Sdk
from raven_agent.side_sessions.learn import learn
from raven_agent.side_sessions.session import SideSessions
from raven_agent.skills import Skills
from raven_agent.storage.memory import MemoryFolder
from raven_import.errors import RefusedError
from raven_import.notes import Reading
from raven_import.volume import Volume
from raven_interface.events import End, Reason
from raven_interface.work import INDEX, Known, Learn, new_id

AT_ONCE = 3
MOST_TRIES = 2  # For one chat. Each of them can ask Claude again after an answer that can't be used.
WAITS_FOR = 5 * MINUTE  # While no side session can succeed.
NEEDS_OWNER = {
    Reason.TOKEN_REFUSED: "Claude doesn't accept the token in .env, so the reading stopped. Do the same step again later.",
    Reason.MODEL_REFUSED: "Your plan or API key doesn't have the model that reads the chats, so the reading stopped. "
    "Another plan or key can have it.",
}
WAITS = "Your Claude plan or API key is at its limit, or its service doesn't work now. I go on by myself."
GOES_ON = "Claude works again."

Say = Callable[[str], object]


class DirectSdk(RealSdk):
    """Only for side sessions. The import runs before there is an agent, so it asks Claude itself, with the login from
    `.env`. No tool runs here, so nothing that a stranger wrote can use it."""

    def __init__(self, settings: Settings) -> None:
        self._login = (
            {"ANTHROPIC_API_KEY": settings.claude_api_key}
            if settings.claude_api_key
            else {"CLAUDE_CODE_OAUTH_TOKEN": settings.claude_token}
        )

    def _environment(self) -> dict[str, str]:
        return {**self._login, "CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC": "1"}


def read_chats(volume: Volume, me: Path, sdk: Sdk, chosen: list[int], say: Say) -> None:
    """Read these chats, and wait as long as that takes. It says how it goes on."""
    OwnerProfile(volume.data, me, volume.log)  # Copies the voice and the facts, or says what is wrong with them.
    for chat, each in volume.notes.now.chats.items():  # What a stop left half done.
        if each.reading and len(messages := volume.chats.messages(chat)) > volume.settings.messages_kept:
            volume.write_history(chat, volume.kept(messages))
    with TemporaryDirectory() as folder:  # In the container, it is only in its memory.
        asyncio.run(_read_all(FirstMemories(volume, sdk, Path(folder), say), chosen))


async def _read_all(reader: FirstMemories, chosen: list[int]) -> None:
    # It would print an error, and that can quote a chat.
    asyncio.get_running_loop().set_exception_handler(lambda *_: None)
    await asyncio.gather(*map(reader.read, chosen))  # The first error ends it, and then all others end too.


class FirstMemories:
    def __init__(self, volume: Volume, sdk: Sdk, folder: Path, say: Say) -> None:
        self._volume = volume
        self._say = say
        self._is_waiting = False
        self._room = asyncio.Semaphore(AT_ONCE)
        History(folder, volume.chats).write()  # The messages, as the agent reads them.
        self._chats = folder / FOLDER
        self._memory = MemoryFolder(folder)
        self._memory.take(Known(voice="", facts="", people=[]))
        self._side = SideSessions(sdk, Preferences(folder / "settings.json", sdk.models, Skills(folder)))

    async def read(self, chat: int) -> None:
        async with self._room:
            tries = 0
            while tries < MOST_TRIES:
                end, seconds = await self._learn(chat)
                if end.why in NEEDS_OWNER:
                    raise RefusedError(NEEDS_OWNER[end.why])
                if end.why in (Reason.PLAN_LIMIT, Reason.SERVICE_DOWN):  # It isn't about this chat.
                    if not self._is_waiting:
                        self._say(WAITS)
                    self._is_waiting = True
                    await sleep(WAITS_FOR)
                    continue
                if self._is_waiting:
                    self._say(GOES_ON)
                self._is_waiting = False
                if end.why is None:
                    self._keep(chat, end, seconds)
                    return
                tries += 1
            self._give_up(chat)

    async def _learn(self, chat: int) -> tuple[End, float]:
        name, until = self._volume.chats.state(chat).name, self._volume.chats.messages(chat)[-1].id
        asked = Learn(id=new_id(), chat=chat, name=name, since=0, until=until)
        began = monotonic()
        end = await learn(self._side, self._memory, self._chats, Job(self._chats, StoredJob(work=asked)))
        return end, monotonic() - began

    def _keep(self, chat: int, end: End, seconds: float) -> None:
        chats, messages = self._volume.chats, self._volume.chats.messages(chat)
        shutil.rmtree(chats.memory(chat), ignore_errors=True)
        if text := self._memory.of(chat):
            write_whole(chats.memory(chat) / INDEX, text)
        chats.change(chat, learned=messages[-1].id)
        reading = Reading(messages=len(messages), seconds=seconds, cost=end.cost)
        self._volume.notes.change_chat(chat, reading=reading, gave_up=False)
        # Only now, or a stop in between would make Claude read the chat again without the older ones.
        self._volume.write_history(chat, self._volume.kept(messages))

    def _give_up(self, chat: int) -> None:
        """Raven can learn from the messages that it keeps by itself. A later try reads only these, unless the owner brings
        the others back."""
        self._volume.notes.change_chat(chat, gave_up=True)
        self._volume.write_history(chat, self._volume.kept(self._volume.chats.messages(chat)))
