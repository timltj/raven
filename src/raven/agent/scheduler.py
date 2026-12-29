"""What Claude does beside the loop: which run starts next, and what happens with its result.

What waits is on the disk, and each `Source` finds it there. So a restart loses nothing.
"""

from collections.abc import Callable, Sequence
from collections.abc import Set as AbstractSet
from concurrent.futures import Future
from dataclasses import dataclass
from threading import Thread
from typing import Any, Protocol

from raven.agent.client import AgentAwayError
from raven.core import events as E
from raven.core.log import Log

RunBeside = Callable[[Callable[[], Any]], Future[Any]]


@dataclass(frozen=True)
class NextRun:
    """A run of Claude that is due, and what follows from it.

    `ask` runs in a thread of its own. It has all that it needs, and touches no file and no log of the app. All that it may
    ask of Telegram is a download. `finish` and `fail` run in the loop, and must be able to run again after an `OSError`,
    such as a full disk.
    """

    chat: int  # Two runs for one chat never go on at the same time.
    ask: Callable[[], Any]
    finish: Callable[[Any], object]
    fail: Callable[[BaseException], object]  # Also gets what `finish` raised. A bug is in the log already.
    log: Log | None = None  # With the id of the run, if it has one.


class Source(Protocol):
    """A kind of work."""

    def next_run(self, busy: AbstractSet[int]) -> NextRun | None:
        """The next one that is due now and not about one of these chats. The scheduler starts it at once."""

    def next_due(self) -> float | None:
        """When the next one is due, or None if nothing waits."""


class Scheduler:
    def __init__(self, sources: Sequence[tuple[Source, int]], run_beside: RunBeside, log: Log) -> None:
        """The sources, with the first one first, and how many runs each of them may have at once."""
        self._sources = sources
        self._run_beside = run_beside
        self._log = log
        self._running: list[tuple[Source, NextRun, Future[Any]]] = []

    @property
    def busy(self) -> set[int]:
        """The chats that have a run now."""
        return {run.chat for _, run, _ in self._running}

    def next_due(self) -> float | None:
        return min((due for source, _ in self._sources if (due := source.next_due()) is not None), default=None)

    def finish_ready(self) -> None:
        """Hand over each result that has come back. If it can't be written, it stays here and comes again. To drop it
        would pay for the same run once more."""
        for entry in [entry for entry in self._running if entry[2].done()]:
            _, run, future = entry
            error = future.exception()
            if error is None:
                try:
                    run.finish(future.result())
                except OSError:
                    raise
                except Exception as bug:
                    error = bug
            if error is not None:
                if not isinstance(error, AgentAwayError):
                    (run.log or self._log).event(E.WORK_FAILED, error=error)
                run.fail(error)
            self._running.remove(entry)

    def start_due(self) -> None:
        for source, most in self._sources:
            while sum(running is source for running, _, _ in self._running) < most:
                if (run := source.next_run(self.busy)) is None:
                    break
                self._running.append((source, run, self._run_beside(run.ask)))


def run_in_thread(work: Callable[[], Any]) -> Future[Any]:
    """Start work in a thread that doesn't keep the program alive, so that a stop never waits for Claude."""
    future: Future[Any] = Future()

    def run() -> None:
        try:
            future.set_result(work())
        except BaseException as error:
            future.set_exception(error)

    Thread(target=run, daemon=True).start()
    return future
