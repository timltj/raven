"""Learn once a day: for each chat with new messages, a side session brings the memory of that person up to
date. It begins an hour before the digest, so that the digest can name these chats.

`learned` in the state of a chat is the newest message that the memory has learned from. It changes only when the end of
the work is here. So nothing is learned twice, and what failed comes again on the next day, together with what is new then.
"""

from collections.abc import Set as AbstractSet
from functools import partial
from pathlib import Path

from raven.agent.retry_policy import Tries
from raven.agent.scheduler import NextRun
from raven.agent.work_requests import AgentLink, Callbacks, Instead, Kept, Traced, WorkRequests, anew, run_of
from raven.chats.store import ChatStore
from raven.core import events as E
from raven.core.clock import HOUR, MINUTE, local
from raven.core.events import Kind
from raven.core.log import Log
from raven.core.storage import Record, StateFile
from raven_interface.events import End
from raven_interface.work import Learn, new_id

LEARNS = -4  # In place of the id of a chat, for the scheduler. A card for the same person doesn't wait for this.
TRIES = Tries(most=1, after_away=MINUTE)  # The next one comes with the next day.
WITHOUT_DIGEST = 21  # The hour that counts then.


class ToLearn(Record):
    work: Learn
    as_of: int  # From `Traces.number`.


class LearningState(Record):
    began: int = 0  # The last time that the chats of a day were chosen.
    asked: list[ToLearn] = []  # Those that have no end yet.
    try_at: int = 0  # While Claude can't work for anyone.
    changed: dict[int, int] = {}  # When the memory of a chat last grew.


class AgentLearning:
    """A `Source` of runs. One at a time, so that the agent always has a free place for a card."""

    def __init__(self, folder: Path, agent: AgentLink, chats: ChatStore, digest_at: int | None) -> None:
        self._agent = agent
        self._chats = chats
        self._hour = ((WITHOUT_DIGEST if digest_at is None else digest_at) - 1) % 24
        self._clock = agent.clock
        self._state = StateFile(folder / "learning.json", LearningState())
        if self._state.was_damaged:
            agent.log.event(E.FILE_DAMAGED)
        kept = Kept(lambda: self._state.now.asked, lambda its, **more: self._state.change(asked=its, **more))
        self._asking = WorkRequests(agent, TRIES, kept)

    def changed_since(self, at: float) -> list[int]:
        """The chats with new memories, for the digest."""
        return [chat for chat in self._chats.all() if self._state.now.changed.get(chat, 0) > at]

    # --- the runs ---

    def next_due(self) -> float | None:
        if self._asking.is_busy:
            return None
        state = self._state.now
        return self._asking.due(state.try_at) if state.asked else self._asking.due(self._next_day())

    def next_run(self, busy: AbstractSet[int]) -> NextRun | None:
        if self._asking.is_busy or not self._asking.can_ask:
            return None
        if self._clock() >= self._next_day():
            self._choose()
        state = self._state.now
        if self._clock() < state.try_at or not state.asked:
            return None
        asked = state.asked[0]
        chat, log = asked.work.chat, self._agent.log.in_run(asked.work.chat, run_of(asked.work))
        callbacks = Callbacks(
            log,
            answered=partial(self._learned, asked, log),
            again=lambda failures, at: Instead(asked.with_new(work=anew(asked.work)), {"try_at": at}),
            give_up=lambda why, failures: None,
            trace=Traced(Kind.SAVE, [str(chat)], asked.as_of),
        )
        return self._asking.run(asked, LEARNS, callbacks)

    def _next_day(self) -> float:
        """When the chats are chosen the next time."""
        now = local(int(self._clock()))
        today = now.replace(hour=self._hour, minute=0, second=0, microsecond=0).timestamp()
        return today if self._state.now.began < today else today + 24 * HOUR

    def _choose(self) -> None:
        waits, number = {each.work.chat for each in self._state.now.asked}, self._agent.traces.number()
        new = []
        for chat in self._chats.all():
            state, messages = self._chats.state(chat), self._chats.messages(chat)
            if chat not in waits and messages and messages[-1].id > state.learned:
                work = Learn(id=new_id(), chat=chat, name=state.name, since=state.learned, until=messages[-1].id)
                new.append(ToLearn(work=work, as_of=number))
        there = {chat: at for chat, at in self._state.now.changed.items() if self._chats.exists(chat)}
        self._asking.add(*new, began=int(self._clock()), changed=there)

    def _learned(self, asked: ToLearn, log: Log, end: End) -> Instead[ToLearn]:
        chat, changed = asked.work.chat, self._state.now.changed
        if self._chats.exists(chat):
            self._chats.change(chat, learned=asked.work.until)
            changed = {**changed, chat: int(self._clock())} if end.changed else changed
        log.event(E.AGENT_LEARNED, changed=end.changed, seconds=end.seconds, steps=end.steps, cost=end.cost)
        return Instead(more={"changed": changed})
