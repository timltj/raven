"""A draft that comes by itself, from a side session of the agent. When one is due, and what follows from the answer, is in
`replies.py`.

How it is stored, asked for and tried again is in `agent/work_requests.py`.
"""

from collections.abc import Set as AbstractSet
from dataclasses import dataclass
from functools import partial
from pathlib import Path
from typing import Protocol

from raven.agent.attachments import AgentFiles
from raven.agent.client import AgentClient
from raven.agent.health import RunFailedError
from raven.agent.retry_policy import Tries, stats_of, why_none
from raven.agent.scheduler import NextRun
from raven.agent.work_requests import AgentLink, Callbacks, Kept, Traced, WorkRequests, run_of
from raven.cards.attachments import to_look_at
from raven.cards.proposal import Proposal
from raven.cards.stickers import StickersOfOwner
from raven.chats.allowed_links import links_of
from raven.chats.owner_profile import OwnerProfile
from raven.chats.state import ChatState, Message
from raven.chats.store import ChatStore
from raven.core import events as E
from raven.core.events import Kind, NotOpened, Why
from raven.core.log import Log
from raven.core.storage import Record, StateFile
from raven.telegram.links import Links
from raven_interface.events import Card, End, Event, FileNotSeen, Taken
from raven_interface.work import Answer as Said
from raven_interface.work import CardFor, new_id

AT_ONCE = 3
TRIES = Tries(most=3, after_away=10, if_declined=False)
# What Claude hears of its card.
IS_THERE = "The owner gets the card. You are done."
NOTHING_IN_IT = (
    "There is no card, because nothing in it can be shown, or it is too long. All parts of a draft together have at most "
    "2500 characters."
)
CHANGED = "There is no card, because the chat has changed since. You are done: Raven asks you again."


class Going(Record):
    """Work that has no end yet."""

    work: CardFor
    version: str  # Of the messages that it is about.
    as_of: int  # From `Traces.number`.


class DraftRequestsState(Record):
    going: dict[int, Going] = {}  # By the chat.


@dataclass(frozen=True)
class Run:
    """What a run began with."""

    chat: int
    state: ChatState  # As it was then.
    version: str  # Of the messages, to see later if they are still the same.
    given: list[Message]
    log: Log  # Its lines have the id of the run.
    attachments: dict[int, NotOpened | None]  # See `files.Known`. The thread of the run adds what Claude couldn't see.
    as_of: int


class Starter(Protocol):
    """See `Replies`. It counts its failures in a row, and knows what it means to give up."""

    def finish(self, run: Run, answer: Proposal) -> bool:
        """False if the answer is worth nothing, as if there were none."""

    def failures(self, run: Run) -> int | None:
        """The ones before this run, which was no good. None if that doesn't matter, because its answer wouldn't count."""

    def again(self, run: Run, failures: int, at: int) -> None:
        """Keep the new number of failures, and start the next run at this time."""

    def give_up(self, run: Run, why: Why, failures: int) -> None:
        """No run comes by itself any more."""


@dataclass
class Came:
    """What the thread of a run heard."""

    links: Links
    answer: Proposal | None = None  # The last card that can be shown.


class DraftRequests:
    def __init__(
        self,
        folder: Path,
        agent: AgentLink,
        files: AgentFiles,
        chats: ChatStore,
        stickers: StickersOfOwner,
        shared: OwnerProfile,
    ) -> None:
        self._agent = agent
        self._files = files
        self._chats = chats
        self._stickers = stickers
        self._shared = shared
        self._clock = agent.clock
        self._state = StateFile(folder / "drafts.json", DraftRequestsState())
        if self._state.was_damaged:
            agent.log.event(E.FILE_DAMAGED)
        kept = Kept(
            lambda: self._state.now.going.values(),
            lambda its, **more: self._state.change(going={each.work.chat: each for each in its}, **more),
        )
        self._asking = WorkRequests(agent, TRIES, kept)
        self._waits: set[int] = set()  # Chats that are due, and whose attachments are still on their way.

    # --- before a run ---

    @property
    def can_ask(self) -> bool:
        return self._asking.can_ask

    def due(self, at: int | None) -> float | None:
        """See `WorkRequests.due`."""
        return self._asking.due(at)

    def can_start(self, chat: int) -> bool:
        """If not, an attachment must be there first. It is on its way, and the loop looks again when it is there."""
        numbers, _ = self._attachments(chat)
        if not self._files.are_there(chat, numbers):
            self._waits.add(chat)
            return False
        self._waits.discard(chat)
        return True

    def waits(self, chat: int) -> bool:
        """If it is due, and `can_start` said no."""
        return chat in self._waits and (self._chats.state(chat).due_at or 0) <= self._clock()

    def start(self, chat: int, starter: Starter) -> NextRun:
        state, version, given = self._chats.state(chat), self._chats.version(chat), self._chats.messages(chat)
        numbers, left_out = self._attachments(chat)
        going = self._state.now.going.get(chat)
        is_new = going is None or going.version != version
        if going is None or going.version != version:
            self.gone(chat)
            work = CardFor(
                id=new_id(),
                chat=chat,
                name=state.name,
                files=numbers,
                maybe_sent=state.maybe_sent,
                emojis=self._stickers.for_claude(chat),
                stickers=self._stickers.listed(chat),
            )
            going = Going(work=work, version=version, as_of=self._agent.traces.number())
            self._asking.add(going)
        log = self._agent.log.in_run(chat, run_of(going.work))
        if is_new:
            log.event(E.RUN_STARTED, kind=Kind.REPLY, messages=len(given))
        run = Run(chat, state, version, given, log, dict.fromkeys(left_out, NotOpened.TOO_MANY), going.as_of)
        came = Came(links_of(self._chats, chat, self._shared.voice(), self._shared.facts()))
        client = self._agent.client
        callbacks = Callbacks[Going](
            log,
            ask=partial(client.do, going.work, partial(hear, client, going, run, came)),
            # A card counts, however the session ended after it. Without one, there is no answer.
            on_end=lambda end: None if came.answer else why_none(end) or Why.UNUSABLE,
            answered=partial(self._answered, run, came, starter),
            failures=partial(starter.failures, run),
            again=partial(starter.again, run),
            give_up=partial(starter.give_up, run),
            trace=Traced(Kind.REPLY, [str(chat)], going.as_of, about=given[-1].text, is_first=True),
        )
        return self._asking.run(going, chat, callbacks)

    def _attachments(self, chat: int) -> tuple[list[int], list[int]]:
        """Those that the agent gets, and those that are too many."""
        return to_look_at(self._chats.with_files(self._chats.messages(chat)))

    def tidy(self, busy: AbstractSet[int]) -> None:
        """Forget what no run asks for again, such as after a restart if the owner wrote in the chat themselves, or if the
        card was there already."""
        for chat, going in self._state.now.going.items():
            is_done = self._chats.state(chat).judged == going.version
            if chat not in busy and (is_done or going.version != self._chats.version(chat)):
                self._asking.drop(going)

    def gone(self, chat: int) -> None:
        """Nobody needs the work for this chat any more, such as before the chat is deleted."""
        if going := self._state.now.going.get(chat):
            self._asking.drop(going)

    # --- the end of a run ---

    def _answered(self, run: Run, came: Came, starter: Starter, end: End) -> None:
        assert came.answer
        run.log.event(E.RUN_FINISHED, **stats_of(end).took)
        if came.links.broken:
            run.log.event(E.LINK_BROKEN, count=came.links.broken)
        if not starter.finish(run, came.answer):
            raise RunFailedError(Why.UNUSABLE)


def hear(client: AgentClient, going: Going, run: Run, came: Came, event: Event) -> None:
    """In the thread of the run. Only a card for this chat, about the messages of this run, counts. It is a proposal: nothing
    here shows it."""
    if isinstance(event, Taken):  # The stream begins, maybe again.
        came.answer = None
    elif isinstance(event, FileNotSeen):
        run.attachments[event.message] = NotOpened(event.why) if event.why in {*NotOpened} else NotOpened.FAILED
    elif isinstance(event, Card):
        said = CHANGED
        if (event.chat, event.version) == (going.work.chat, going.version):
            its = as_answer(event, came.links)
            came.answer = its or came.answer
            said = IS_THERE if its else NOTHING_IN_IT
        client.answer(going.work.id, Said(event=event.id, said=said))


def as_answer(card: Card, links: Links) -> Proposal | None:
    """With the checks of an answer. None if it has no text, or too much."""
    its = {
        "draft": {
            "kind": "draft",
            "bubbles": [each.model_dump() for each in card.parts],
            **card.model_dump(include={"sticker", "sticker_reply_to", "reaction", "react_to", "serious"}),
        },
        "question": {"kind": "question", "question": card.for_owner},
        "no_reply": {"kind": "no_reply"},
    }[card.shows]
    try:
        return Proposal.model_validate(links.check({**its, "urgent": card.urgent}))
    except ValueError:  # Its text quotes the card.
        return None
