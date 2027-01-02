"""Puts the agent together: its parts, and who does which kind of work. The real start and the tests both begin here."""

from datetime import datetime
from functools import partial
from pathlib import Path
from zoneinfo import ZoneInfo

from raven_agent.conversation import Conversation
from raven_agent.jobs import Jobs
from raven_agent.preferences import Preferences
from raven_agent.sdk import Sdk
from raven_agent.server import make_app
from raven_agent.side_sessions.correct import correct
from raven_agent.side_sessions.draft import Cards
from raven_agent.side_sessions.learn import learn
from raven_agent.side_sessions.look import look_at
from raven_agent.side_sessions.session import SideSessions
from raven_agent.side_sessions.work import Handler, SideWork
from raven_agent.skills import Skills
from raven_agent.storage.attachments import Attachments
from raven_agent.storage.memory import MemoryFolder
from raven_interface.settings import AgentSettings
from raven_interface.work import CardFor, Correct, Learn, LookAtStickers, Work


class Agent:
    """Make it in the loop that it runs in. It does nothing before someone runs `conversation` and `side_work`."""

    def __init__(self, folder: Path, chats: Path, sdk: Sdk, settings: AgentSettings, attachments: Attachments) -> None:
        """`folder` is on the volume of the agent, and `chats` is what the bot writes for it."""
        zone = ZoneInfo(settings.time_zone)
        self.memory = memory = MemoryFolder(folder)
        self.chosen = chosen = Preferences(folder / "settings.json", sdk.models, Skills(folder / "work"))
        self.conversation = Conversation(folder / "conversation.json", sdk, chosen, zone, memory)
        side = SideSessions(sdk, lambda: chosen.now)
        handlers: dict[type[Work], Handler] = {
            CardFor: Cards(side, settings, chosen, chats, memory, attachments, lambda: datetime.now(zone)),
            Correct: partial(correct, side, memory, chats),
            Learn: partial(learn, side, memory, chats),
            LookAtStickers: partial(look_at, side, attachments),
        }
        self.side_work = SideWork(self.conversation.take, handlers)
        self.jobs = Jobs(folder / "jobs", self.side_work.take)
        self.server = make_app(self.jobs, self.conversation, self.side_work, chosen, memory, attachments)
