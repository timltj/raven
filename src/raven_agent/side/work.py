"""The work that goes beside the conversation, such as a card for someone who wrote. Each piece has a task of its own, so the
owner's words never wait for it.
"""

import asyncio
from collections.abc import Awaitable, Callable, Mapping

from raven_agent.jobs import Job
from raven_interface.events import End, Reason
from raven_interface.work import Work

MOST_STARTS = 2  # Of the same work. If the agent stops each time, it can be the reason.

Handler = Callable[
    [Job], Awaitable[End]
]  # Does the work. What it tells the job before the end reaches the bot at once.


class SideWork:
    def __init__(self, conversation: Callable[[Job], object], handlers: Mapping[type[Work], Handler]) -> None:
        """One handler for each kind of work. All other kinds go to the conversation."""
        self._conversation = conversation
        self._handlers = handlers
        self._going: dict[str, tuple[Job, asyncio.Task[None]]] = {}
        self._broken: asyncio.Future[None] = asyncio.get_running_loop().create_future()

    async def run(self) -> None:
        """Until it is cancelled. An error of the disk ends it, and then the program must end too."""
        await self._broken

    def take(self, job: Job) -> None:
        if (handler := self._handlers.get(type(job.work))) is None:
            self._conversation(job)
            return
        task = asyncio.create_task(self._do(job, handler))
        self._going[job.work.id] = job, task
        task.add_done_callback(lambda done: self._is_done(job, done))

    def end(self, number: str) -> None:
        """Nobody needs this one any more."""
        if number in self._going:
            job, task = self._going[number]
            task.cancel()
            if not job.is_over:
                job.tell(End(why=Reason.STOPPED))

    async def _do(self, job: Job, handler: Handler) -> None:
        if job.starts >= MOST_STARTS:
            job.tell(End(why=Reason.FAILED))
            return
        job.begins()
        try:
            end = await handler(job)
        except FileNotFoundError:  # The chat was deleted, or a message with an attachment.
            end = End(why=Reason.FAILED)
        except OSError:
            raise
        except Exception:  # A bug. Its text can quote the chat.
            end = End(why=Reason.FAILED)
        job.tell(end)

    def _is_done(self, job: Job, done: asyncio.Task[None]) -> None:
        self._going.pop(job.work.id, None)
        if not done.cancelled() and (error := done.exception()) and not self._broken.done():
            self._broken.set_exception(error)
