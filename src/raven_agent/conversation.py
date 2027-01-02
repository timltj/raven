"""The one conversation with the owner. It goes on until `/clear`, also after a quiet night and a restart.

Only `run` uses the client of the SDK, except that `_send_more` and `stop` write to it while an answer goes on.
"""

import asyncio
from collections import deque
from collections.abc import Callable
from contextlib import suppress
from pathlib import Path
from time import monotonic
from typing import Any
from uuid import uuid4
from zoneinfo import ZoneInfo

from claude_agent_sdk import (
    ClaudeAgentOptions,
    ClaudeSDKClient,
    PermissionResult,
    PermissionResultAllow,
    PermissionResultDeny,
    ToolPermissionContext,
)

from raven_agent.event_stream import EventStream
from raven_agent.jobs import Job
from raven_agent.preferences import Preferences
from raven_agent.prompt import as_prompt
from raven_agent.sdk import Sdk
from raven_agent.storage.disk import write_whole
from raven_agent.storage.memory import MemoryFolder
from raven_interface.events import Asked, Choice, End, Question, Reason, Thinking
from raven_interface.tools import ASKS
from raven_interface.trace import Trace
from raven_interface.work import NewConversation, Sent, Settings, Words

MOST_STARTS = 2  # Of the same words. If the agent stops each time, they can be the reason.
STOPS_WITHIN = 10  # Seconds. After that, the engine is ended.
NOT_ALLOWED = (
    "Raven doesn't allow that, and the owner can't either. Find another way, or tell them that it isn't possible."
)

NO_ANSWER = "The owner stopped this, and gave no answer."


class State(Sent):
    session: str  # Its id. The SDK has the file.
    cost: float = 0.0  # What the SDK said last. It counts the whole session, also after a restart.
    old: list[str] = []  # Sessions that must go.


class Conversation:
    def __init__(
        self,
        path: Path,
        sdk: Sdk,
        chosen: Preferences,
        zone: ZoneInfo,
        memory: MemoryFolder,
        clock: Callable[[], float] = monotonic,
    ) -> None:
        self._memory = memory
        self._path = path
        self._sdk = sdk
        self._chosen = chosen
        self._zone = zone
        self._clock = clock
        if path.exists():
            self._state = State.model_validate_json(path.read_bytes())
        else:  # The id is on the disk before the SDK makes the file, or a stop would leave a file that nobody knows.
            self._write(State(session=str(uuid4())))
        self._waiting: deque[Job] = deque()
        self._came = asyncio.Event()
        self._client: ClaudeSDKClient | None = None
        self._options = ClaudeAgentOptions()  # Of the latest client.
        self._has = chosen.now  # The settings that the client has.
        self._skills: dict[str, str] = {}  # And the skills.
        self._going: dict[
            str, Job
        ] = {}  # The jobs that the engine has and that have no end, by the id of their prompt.
        self._first: Job | None = None  # What `_answer` began with. The engine may still be starting.
        self._stopped = False  # Someone wants what goes on to end.
        self._by_owner: set[str] = set()  # The ids of the work that the owner stopped.
        self._limit: asyncio.Timeout | None = None  # Of what goes on. It has none until someone stops it.

    # --- what the bot asks ---

    def take(self, job: Job) -> None:
        self._waiting.append(job)
        self._came.set()

    def stop(self, number: str) -> None:
        """End this one. What Claude wrote until now stays, and the conversation goes on."""
        for job in [each for each in self._waiting if each.work.id == number and isinstance(each.work, Words)]:
            self._waiting.remove(job)
            job.tell(End(why=Reason.STOPPED))
        if any(job and job.work.id == number for job in (self._first, *self._going.values())):
            self._by_owner.add(number)
            self._end_soon(STOPS_WITHIN)
            self._stopping = asyncio.create_task(self._interrupt())

    async def _interrupt(self) -> None:
        with suppress(Exception):  # If it doesn't work, the limit ends it.
            if self._client:
                await self._client.interrupt()

    def _end_soon(self, seconds: float) -> None:
        self._stopped = True
        if self._limit:
            self._limit.reschedule(asyncio.get_running_loop().time() + seconds)

    # --- the work, one after the other ---

    async def run(self) -> None:
        """Until it is cancelled. An error of the disk ends it, and then the program must end too."""
        self._delete_old()
        try:
            while True:
                job = await self._next()
                if isinstance(job.work, NewConversation):
                    await self._start_anew()
                    job.tell(End())
                else:
                    await self._answer(job)
        finally:
            await self._disconnect()

    async def _next(self) -> Job:
        while not self._waiting:
            self._came.clear()
            await self._came.wait()
        return self._waiting.popleft()

    async def _start_anew(self) -> None:
        await self._disconnect()
        old = [*self._state.old, self._state.session]
        self._write(State(session=str(uuid4()), old=old))
        self._delete_old()

    def _delete_old(self) -> None:
        for session in self._state.old:
            self._sdk.delete(session)
        if self._state.old:
            self._write(self._state.model_copy(update={"old": []}))

    async def _answer(self, first: Job) -> None:
        """Answer these words, and all that the owner types meanwhile."""
        self._first, self._stopped, hearing, began = first, False, EventStream(), self._clock()
        try:
            async with asyncio.timeout(None) as self._limit:
                client = await self._connected()
                if self._stopped:  # Before the engine heard of it.
                    first.tell(End(why=Reason.STOPPED))
                    return
                await self._send(client, first)
                self._first = None  # From now on it is in `_going`, until it has its end.
                more = asyncio.create_task(self._send_more(client))
                try:
                    while self._going:
                        turns = hearing.turns
                        async for message in client.receive_response():
                            for event in hearing.hear(message):
                                if self._chosen.now.shows_thinking or not isinstance(event, Thinking):
                                    next(iter(self._going.values())).tell(event)
                        if hearing.turns == turns:
                            raise ConnectionError("the engine ended without a result")
                        if self._finish(hearing, began):
                            hearing, began = EventStream(), self._clock()
                finally:
                    more.cancel()
                    await asyncio.gather(more, return_exceptions=True)
        except Exception:  # Its text can quote the chat. The engine is gone, never came, or didn't stop in time.
            await self._give_up(first, hearing, began)
        finally:
            self._first = self._limit = None

    def _current(self) -> Job | None:
        """What Claude works on now. A tool that it calls belongs to that."""
        return next(iter(self._going.values()), None)

    async def _connected(self) -> ClaudeSDKClient:
        if self._client and self._is_outdated():
            await self._disconnect()
        if self._client is None:
            self._has, self._skills = self._chosen.now, self._chosen.skills.texts()
            self._client = self._sdk.client(self._state.session, self._has, self._current, self._can_use_tool)
            self._options = self._client.options
            await self._client.connect()
        return self._client

    def _is_outdated(self) -> bool:
        """If the owner changed something that the SDK takes only for a new client, or Claude a skill. The new one goes on
        in the session."""
        return (
            _only_at_a_start(self._has) != _only_at_a_start(self._chosen.now)
            or self._skills != self._chosen.skills.texts()
        )

    async def _can_use_tool(self, tool: str, given: dict[str, Any], context: ToolPermissionContext) -> PermissionResult:
        """The SDK calls it for a question to the owner, and waits without a limit. The mode "auto" decides about all else,
        so the owner is never asked for a permission."""
        job = self._current()
        if tool != ASKS or job is None:
            return PermissionResultDeny(message=NOT_ALLOWED)
        questions = [_asked(each) for each in given["questions"]]
        answer = await job.ask(lambda number: Question(id=number, questions=questions))
        if answer is None:
            return PermissionResultDeny(message=NO_ANSWER)
        return PermissionResultAllow(updated_input={**given, "answers": answer.answers})

    async def _disconnect(self) -> None:
        client, self._client = self._client, None
        if client:
            with suppress(Exception):
                await client.disconnect()

    async def _send(self, client: ClaudeSDKClient, job: Job) -> None:
        assert isinstance(job.work, Words)
        # A new id for each try, because the engine leaves out a message whose id it knows.
        number, text = str(uuid4()), as_prompt(job.work, self._zone, is_again=job.starts > 0)
        self._going[number] = job  # Before anything can fail, so that `_give_up` knows it.
        job.begins()
        if self._has.model != self._chosen.now.model:
            self._has = self._has.model_copy(update={"model": self._chosen.now.model})
            await client.set_model(self._has.model)

        async def prompt() -> Any:
            yield {
                "type": "user",
                "uuid": number,
                "message": {"role": "user", "content": text},
                "parent_tool_use_id": None,
            }

        await client.query(prompt())

    async def _send_more(self, client: ClaudeSDKClient) -> None:
        """What comes during an answer goes to the engine at once. It takes it into this answer, or answers it next."""
        while True:
            self._came.clear()
            while self._waiting:
                is_outdated = self._is_outdated()
                # With other settings, the words wait for the end of this answer and a new client. Only `/clear` ends it.
                if any(
                    isinstance(each.work, NewConversation) for each in [*self._waiting][: None if is_outdated else 1]
                ):
                    self._end_soon(0)
                    return
                if is_outdated:
                    break
                try:
                    await self._send(client, self._waiting.popleft())
                except Exception:  # The engine is gone. The limit tells `_answer`, which starts all of it again.
                    if self._limit:
                        self._limit.reschedule(0)
                    return
            await self._came.wait()

    # --- the end ---

    def _finish(self, hearing: EventStream, began: float) -> bool:
        """False if these turns were about nothing that the owner typed, such as the end of something in the background.
        Then what Claude said in them goes into the next answer."""
        done = [number for number in self._going if number in hearing.answers]
        if not done and (self._stopped or hearing.why):  # These can come without an id. The oldest one was going on.
            done = [next(iter(self._going))]
        if not done:
            return False
        why = Reason.STOPPED if self._stopped and hearing.why else hearing.why
        self._stopped = False
        if self._limit:
            self._limit.reschedule(None)
        self._tell_end([self._going.pop(number) for number in done], hearing, why, began)
        if self._going and self._waiting and isinstance(self._waiting[0].work, NewConversation):
            self._end_soon(0)  # It came at the same moment, and must not wait for the next answer.
        return True

    def _tell_end(self, jobs: list[Job], hearing: EventStream, why: Reason | None, began: float) -> None:
        first, *others = jobs
        cost = self._its_cost(hearing.total_cost)
        for job in others:
            # If nothing was answered, each of them must hear why, because the bot asks each one again.
            job.tell(
                End(answered_with=first.work.id) if why in (None, Reason.STOPPED, Reason.DECLINED) else End(why=why)
            )
        first.tell(
            End(
                text=hearing.text,
                why=why,
                cost=cost,
                steps=hearing.steps,
                seconds=round(self._clock() - began, 1),
                trace=self._trace(jobs, hearing),
                corrected=self._memory.take_out_deleted(),  # Claude can have saved them again in this answer.
                links=hearing.links.all,
            )
        )

    def _trace(self, jobs: list[Job], hearing: EventStream) -> Trace | None:
        asked = [
            as_prompt(job.work, self._zone, is_again=job.starts > 1) for job in jobs if isinstance(job.work, Words)
        ]
        is_whole = all(job.starts <= 1 for job in jobs)
        return hearing.heard.trace(self._options, self._state.session, asked, is_whole)

    def _its_cost(self, total: float | None) -> float:
        """The SDK gives the cost of the whole session. If it ever counts from 0 again, that is the cost of this answer."""
        if total is None:
            return 0.0
        before = self._state.cost
        self._write(self._state.model_copy(update={"cost": total}))
        return total - before if total >= before else total

    async def _give_up(self, first: Job, hearing: EventStream, began: float) -> None:
        """End the engine. The same words come again with a new one, but not for ever."""
        await self._disconnect()
        was_sent = bool(self._going)
        jobs = list(self._going.values()) or [first]
        self._going.clear()
        if self._stopped:
            is_new = any(isinstance(each.work, NewConversation) for each in self._waiting)  # That ends all of them.
            stopped = [job for job in jobs if is_new or job.work.id in self._by_owner]
            if stopped:
                self._tell_end(stopped, hearing, Reason.STOPPED, began)
            jobs = [job for job in jobs if job not in stopped]  # What the owner typed meanwhile still gets its answer.
            if not jobs:
                return
            hearing = EventStream()
        if not was_sent:  # It didn't even connect. That counts each time, or it would go on for ever.
            first.begins()
        failed = [job for job in jobs if job.starts >= MOST_STARTS]
        for job in reversed(jobs):
            if job not in failed:
                self._waiting.appendleft(job)
        corrected = self._memory.take_out_deleted()
        for job in failed:  # The first one has the trace for all of them.
            trace = self._trace(failed, hearing) if job is failed[0] else None
            job.tell(End(why=Reason.FAILED, trace=trace, corrected=corrected))

    def _write(self, state: State) -> None:
        write_whole(self._path, state.model_dump_json())
        self._state = state


def _asked(given: dict[str, Any]) -> Asked:
    return Asked(
        text=given["question"],
        choices=[Choice(label=each["label"], description=each.get("description", "")) for each in given["options"]],
        several=given.get("multiSelect", False),
    )


def _only_at_a_start(settings: Settings) -> tuple[object, ...]:
    return settings.effort, settings.tools_off, settings.skills_off
