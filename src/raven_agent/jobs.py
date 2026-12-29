"""The work that the bot asked for, each with its events. What counts is on the disk before anyone hears of it."""

import asyncio
from collections.abc import AsyncIterator, Callable
from pathlib import Path

from raven_agent.storage.disk import write_whole
from raven_interface.events import (
    ALIVE_EVERY,
    Alive,
    Card,
    End,
    Event,
    FileWanted,
    Question,
    QuestionOver,
    ShowStickers,
    Taken,
    Text,
    Thinking,
)
from raven_interface.work import Answer, Sent, Work


class StoredJob(Sent):
    work: Work
    starts: int = 0  # How often it began. More than once only if the agent or the engine stopped in the middle.
    events: list[Event] = []  # Those that count.


class Job:
    """One piece of work. Any number of streams can follow it, and each one gets all of its events."""

    def __init__(self, path: Path, stored: StoredJob) -> None:
        self._path = path
        self._stored = stored
        self._events: list[Event] = [Taken(), *stored.events]
        self._more = asyncio.Event()
        self._waits: dict[str, asyncio.Future[Answer | None]] = {}  # By the id of the event.

    @property
    def work(self) -> Work:
        return self._stored.work

    @property
    def starts(self) -> int:
        return self._stored.starts

    @property
    def is_over(self) -> bool:
        return isinstance(self._events[-1], End)

    def begins(self) -> None:
        """Call it before anything is paid for. Whoever waited for an answer is gone."""
        self._let_go()
        over = {each.id for each in self._stored.events if isinstance(each, QuestionOver)}
        for event in self._stored.events:
            if isinstance(event, Question) and event.id not in over:
                self.tell(QuestionOver(id=event.id))
        self._write(self._stored.model_copy(update={"starts": self.starts + 1}))

    def tell(self, event: Event) -> None:
        if not isinstance(event, Text | Thinking):
            self._write(self._stored.model_copy(update={"events": [*self._stored.events, event]}))
        self._events.append(event)
        self._more.set()
        self._more = asyncio.Event()
        if isinstance(event, End):
            self._let_go()

    async def ask(self, make: Callable[[str], Question | Card | ShowStickers | FileWanted]) -> Answer | None:
        """Tell an event that needs the bot, and wait for its answer. `make` gets the id for it. None if this start of the
        work is over before that."""
        event = make(f"{self.work.id}-{len(self._stored.events) + 1}")
        its: asyncio.Future[Answer | None] = asyncio.get_running_loop().create_future()
        self._waits[event.id] = its
        self.tell(event)
        return await its

    def answer(self, answer: Answer) -> bool:
        """False if nobody waits for it any more, such as after a stop. True also if the same answer came before, because
        the bot sends it again if it didn't hear that it came."""
        its = self._waits.get(answer.event)
        if its is None or its.cancelled():
            return False
        if not its.done():
            its.set_result(answer)
        return its.result() is not None

    def _let_go(self) -> None:
        for its in self._waits.values():
            if not its.done():
                its.set_result(None)

    def _write(self, stored: StoredJob) -> None:
        write_whole(self._path, stored.model_dump_json())
        self._stored = stored

    async def stream(self) -> AsyncIterator[Event]:
        """From the first event to the end."""
        at = 0
        while True:
            for event in self._events[at:]:
                at += 1
                yield event
                if isinstance(event, End):
                    return
            if at < len(self._events):  # Something came while the reader was slow.
                continue
            try:
                await asyncio.wait_for(self._more.wait(), ALIVE_EVERY)
            except TimeoutError:
                yield Alive()


class Jobs:
    """Each job is a file with its id as the name."""

    def __init__(self, folder: Path, start: Callable[[Job], object]) -> None:
        """`start` gets each job once in the life of this program, in the order in which the bot asked."""
        folder.mkdir(mode=0o700, parents=True, exist_ok=True)
        self._folder = folder
        self._start = start
        self._jobs: dict[str, Job] = {}

    def take(self, work: Work) -> Job:
        """The job for this work. If its id is known, nothing starts again that is over or goes on."""
        if job := self._jobs.get(work.id):
            return job
        path = self._path(work.id)
        stored = StoredJob.model_validate_json(path.read_bytes()) if path.exists() else StoredJob(work=work)
        job = Job(path, stored)
        if not path.exists():
            write_whole(path, stored.model_dump_json())
        self._jobs[work.id] = job
        if not job.is_over:
            self._start(job)
        return job

    def answer(self, number: str, answer: Answer) -> bool:
        job = self._jobs.get(number)
        return job is not None and job.answer(answer)

    def forget(self, number: str) -> None:
        """The bot has its end."""
        self._path(number).unlink(missing_ok=True)
        self._jobs.pop(number, None)

    def _path(self, number: str) -> Path:
        return self._folder / f"{number}.json"
