"""What follows when a message is edited or deleted, or a whole chat: the agent takes out of the memory what came from it, and
the conversation hears with the owner's next words what no longer counts.

`ChatState.fix` has the messages that changed, from before they change on the disk, and no draft comes while something is
noted there, because no draft may use words that are gone. A chat that is gone has no folder, so that one is noted here.

An answer that goes on meanwhile can still have the old words, and write them down after the correction. So once it is over,
the agent looks once more.
"""

from collections.abc import Collection
from collections.abc import Set as AbstractSet
from functools import partial
from pathlib import Path
from typing import Protocol

from raven.agent.retry_policy import Tries, why_none
from raven.agent.scheduler import NextRun
from raven.agent.traces.deletion import Deletion
from raven.agent.work_requests import AgentLink, Callbacks, Instead, Kept, WorkRequests, anew, run_of
from raven.chats.state import Edited
from raven.chats.store import ChatStore
from raven.core import events as E
from raven.core.events import Why
from raven.core.log import Log
from raven.core.storage import Record, StateFile
from raven.telegram.bot_chat import MENU, BotChat
from raven_interface.events import End
from raven_interface.work import Correct, new_id

TRIES = Tries(most=None, after_away=5)
MOST_FAILURES = 3  # Of Claude. After that, the agent does it without Claude.


class Answers(Protocol):
    """What a correction needs of the conversation. `app.py` gives it."""

    @property
    def unfinished(self) -> list[str]: ...

    def on_changed(self, chat: int, numbers: Collection[int], are_deleted: bool, is_gone: bool = False) -> None: ...


class ToDo(Record):
    work: Correct
    # What it is about in the state of the chat. Empty for a chat that is gone, and for a second look.
    done: list[Edited] = []
    during: list[str] = []  # The answers that went on when it was made, by the ids of their work.
    after: list[str] = []  # For a second look: the answers that it waits for.
    at: int = 0
    failures: int = 0


class CorrectionsState(Record):
    to_do: list[ToDo] = []


class Corrections:
    """A `Source` of runs. Each one is a call to the agent."""

    def __init__(
        self,
        folder: Path,
        agent: AgentLink,
        conversation: Answers,
        chats: ChatStore,
        bot_chat: BotChat,
        forgotten: Deletion,
        wait: int,
    ) -> None:
        """`wait`: seconds from the latest change to the correction, as for a draft."""
        self._agent = agent
        self._conversation = conversation
        self._chats = chats
        self._bot_chat = bot_chat
        self._forgotten = forgotten
        self._wait = wait
        self._clock = agent.clock
        self._state = StateFile(folder / "corrections.json", CorrectionsState())
        if self._state.was_damaged:
            agent.log.event(E.FILE_DAMAGED)
        kept = Kept(lambda: self._state.now.to_do, lambda its, **more: self._state.change(to_do=its, **more))
        self._asking = WorkRequests(agent, TRIES, kept)

    def changed(self, chat: int, numbers: Collection[int], are_deleted: bool) -> None:
        """These messages were edited or deleted. Without numbers, nobody knows which. Call it before they change on the
        disk, so that a stop in between loses nothing."""
        now, before = int(self._clock()), self._chats.state(chat).fix
        new = [Edited(id=number, at=now, is_deleted=are_deleted) for number in sorted(numbers)]
        fix = [*before, *(each for each in new if each not in before)]
        self._chats.change(chat, fix=fix, fix_at=now + self._wait, fix_failures=0)
        self._conversation.on_changed(chat, numbers, are_deleted)

    def chat_gone(self, chat: int, numbers: Collection[int]) -> None:
        """Call it before the folder of the chat goes. `numbers` are all messages that may be named somewhere."""
        noted = {each.id for each in self._chats.state(chat).fix}
        deleted = sorted({*numbers, *noted})
        there = [each.work for each in self._state.now.to_do]
        if not any(each.is_gone and (each.chat, each.deleted) == (chat, deleted) for each in there):
            work = Correct(id=new_id(), chat=chat, deleted=deleted, is_gone=True)
            self._asking.add(ToDo(work=work, during=self._conversation.unfinished))
        self._conversation.on_changed(chat, (), are_deleted=True, is_gone=True)

    # --- the runs ---

    def next_due(self) -> float | None:
        times = [float(each.at) for each in self._state.now.to_do if self._can_start(each)]
        noted = [self._chats.state(chat) for chat in self._chats.all() if not self._is_noted(chat)]
        return self._asking.due(min([*times, *(state.fix_at for state in noted if state.fix)], default=None))

    def next_run(self, busy: AbstractSet[int]) -> NextRun | None:
        if not self._asking.can_ask:  # Without the memory of before, that one could come after the correction.
            return None
        now = self._clock()
        for chat in self._chats.all():
            state = self._chats.state(chat)
            if state.fix and state.fix_at <= now and not self._is_noted(chat):
                deleted = {each.id for each in state.fix if each.is_deleted}
                work = Correct(
                    id=new_id(),
                    chat=chat,
                    edited=sorted({each.id for each in state.fix} - deleted),
                    deleted=sorted(deleted),
                    by_program=state.fix_failures >= MOST_FAILURES,
                )
                self._asking.add(ToDo(work=work, done=state.fix, during=self._conversation.unfinished))
        for each in self._state.now.to_do:
            if self._can_start(each) and each.at <= now and each.work.chat not in busy:
                return self._run(each)
        return None

    def _run(self, its: ToDo) -> NextRun:
        if its.after and self._chats.exists(its.work.chat):  # The person wrote again since, so this is a new chat.
            its = its.with_new(work=its.work.model_copy(update={"is_gone": False}))
        log = self._agent.log.in_run(its.work.chat, run_of(its.work))
        callbacks = Callbacks(
            log,
            answered=partial(self._corrected, its, log),
            again=partial(self._again, its),
            give_up=lambda why, failures: None,  # Never: see `TRIES`.
            failures=partial(self._failures, its),
            on_end=self._on_end,
        )
        return self._asking.run(its, its.work.chat, callbacks)

    def _can_start(self, its: ToDo) -> bool:
        return not self._asking.is_running(its) and not {*its.after} & {*self._conversation.unfinished}

    def _is_noted(self, chat: int) -> bool:
        """If a run about the messages that this chat has noted is under way."""
        return any(each.done and each.work.chat == chat for each in self._state.now.to_do)

    # --- the end of one ---

    def _on_end(self, end: End) -> Why | None:
        self._agent.traces.forget(_files(end))  # Also if a part of it failed.
        return why_none(end)

    def _corrected(self, its: ToDo, log: Log, end: End) -> Instead[ToDo] | None:
        work, corrected = its.work, _files(end)
        if corrected:
            log.event(E.MEMORY_CORRECTED, files=len(corrected))
        if corrected and work.deleted:
            self._bot_chat.empty(MENU)  # The page of `/memory` can show the deleted words.
        if its.done and self._chats.exists(work.chat):
            self._done(work.chat, its.done)
        unfinished = [] if its.after else sorted({*its.during, *self._conversation.unfinished})
        return Instead(ToDo(work=anew(work), after=unfinished)) if unfinished else None

    def _failures(self, its: ToDo) -> int | None:
        if not its.done:
            return its.failures
        return self._chats.state(its.work.chat).fix_failures if self._chats.exists(its.work.chat) else None

    def _again(self, its: ToDo, failures: int, at: int) -> Instead[ToDo] | None:
        """It comes again until it works, and in the end without Claude. What the chat notes meanwhile comes along."""
        if its.done:
            self._chats.change(its.work.chat, fix_at=at, fix_failures=failures)
            return None
        work = anew(its.work, by_program=failures >= MOST_FAILURES)
        return Instead(its.with_new(work=work, at=at, failures=failures))

    def _done(self, chat: int, done: list[Edited]) -> None:
        """The memory is right again."""
        self._forgotten.chat(chat)  # Once more: until now, the memory had the old words, and a new trace can have them.
        left = [each for each in self._chats.state(chat).fix if each not in done]  # It changed during the run.
        self._chats.change(chat, fix=left, fix_failures=0)


def _files(end: End) -> list[int | None]:
    """Whose files of the memory were corrected. If nobody knows, it can be any of them."""
    return [None] if end.corrected is None else end.corrected
