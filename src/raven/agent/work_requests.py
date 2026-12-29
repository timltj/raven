"""The one way to ask the agent for something. A feature gives it the work, and says what happens with the answer, or with the
reason why there is none.

The work is in the stored file of its feature, with an id, before the agent hears of it. It stays there until all that
follows from its end is stored too. So after a stop of either one, the same work goes there again, gets the same end, and
nothing is lost or paid for twice.

`AgentLink` is what all features share, and each of them has an `WorkRequests` for its own work.
"""

from collections.abc import Callable, Collection, Mapping, Sequence
from collections.abc import Set as AbstractSet
from contextlib import suppress
from dataclasses import dataclass, field
from functools import partial
from typing import Any, Protocol

from raven.agent.client import AgentAwayError, AgentClient
from raven.agent.health import Health, RunFailedError
from raven.agent.retry_policy import AGENT_AWAY, Then, Tries, after_failure, stats_of, why_none
from raven.agent.scheduler import NextRun
from raven.agent.traces.traces import Traces
from raven.core import events as E
from raven.core.events import Kind, Why
from raven.core.log import Log
from raven_interface.events import End, Reason
from raven_interface.work import Known, Sent, Took, Work, new_id

AGENT = -1  # In place of the id of a chat, for the scheduler.
AGAIN = 5  # Seconds until the next try, if the agent is away.
FORGETS_AGAIN = 60


@dataclass(frozen=True)
class Over:
    """The part of a stored file with the ids of the work whose end is here, so the agent can forget it."""

    read: Callable[[], Sequence[str]]
    write: Callable[[list[str]], object]


class AgentLink:
    """A `Source` of runs. They give the agent its memory, before anybody may ask it for something, and tell it what it can
    forget."""

    def __init__(
        self,
        client: AgentClient,
        known: Callable[[], Known],
        has_it: Callable[[], object],
        over: Over,
        health: Health,
        traces: Traces,
        clock: Callable[[], float],
        log: Log,
    ) -> None:
        """The agent gets what `known` returns at each start, and once it has all of that, `has_it` is called."""
        self.client = client
        self.health = health
        self.traces = traces
        self.clock = clock
        self.log = log
        self.has_memory = False  # Since the start of the bot or since it was away.
        self._known = known
        self._has_it = has_it
        self._over = over
        self._holds: list[Callable[[], Collection[str]]] = []
        self._gives_memory = False
        self._told_kept = False
        self._try_at = 0.0
        self._away_since: float | None = None
        self._forget_at: float | None = 0.0  # None while a run does it.

    @property
    def away_for(self) -> float | None:
        """Seconds. None if it is there, and while it is asked: the host can have slept, and then a long time says nothing."""
        return None if self._away_since is None or self._gives_memory else self.clock() - self._away_since

    def hold(self, ids: Callable[[], Collection[str]]) -> None:
        """The agent must not forget this work yet, also if it is noted as over. After a stop, the bot asks for it again."""
        self._holds.append(ids)

    def is_over(self, work: str) -> None:
        """The bot is done with this work. The agent forgets it once nobody holds it any more."""
        if work not in (over := self._over.read()):
            self._over.write([*over, work])

    # --- the runs ---

    def next_due(self) -> float | None:
        if not self.has_memory:
            return None if self._gives_memory else self._try_at
        return self._forget_at if self._to_forget else None

    def next_run(self, busy: AbstractSet[int]) -> NextRun | None:
        has_failed, self.client.has_failed = self.client.has_failed, False
        # Whoever called it. From now on it is asked again and again until it is there, also if only people write.
        self.has_memory = self.has_memory and not has_failed
        return self._next_forgotten() if self.has_memory else self._next_memory()

    def _next_memory(self) -> NextRun | None:
        """At each start, when the agent was away, and before anything else. The agent takes it only if it has none, so it can
        get it again and again."""
        if self._gives_memory or self.clock() < self._try_at:
            return None
        self._gives_memory, known = True, self._known()

        def finish(took: Took) -> None:
            if took is not Took.NO or not known.people:  # Else the agent has another memory, and only here is this one.
                self._has_it()
            self._gives_memory, self.has_memory, self._away_since = False, True, None
            if took is Took.NOW:
                self.log.event(E.AGENT_GOT_MEMORY)
            elif took is Took.NO and known.people and not self._told_kept:
                self._told_kept = True
                self.log.event(E.AGENT_KEPT_MEMORY)

        def fail(_: BaseException) -> None:
            now = self.clock()
            self._gives_memory, self._try_at = False, now + AGAIN
            self._away_since = now if self._away_since is None else self._away_since

        return NextRun(AGENT, ask=partial(self.client.give_memory, known), finish=finish, fail=fail)

    @property
    def _to_forget(self) -> list[str]:
        if not (over := self._over.read()):
            return []
        held = {each for ids in self._holds for each in ids()}
        return [each for each in over if each not in held]

    def _next_forgotten(self) -> NextRun | None:
        over = self._to_forget
        if not over or self._forget_at is None or self.clock() < self._forget_at:
            return None
        self._forget_at = None

        def forget() -> None:
            for work in over:
                self.client.forget(work)

        def finish(_: None) -> None:
            self._over.write([each for each in self._over.read() if each not in over])
            self._forget_at = 0.0

        def fail(_: BaseException) -> None:
            self._forget_at = self.clock() + FORGETS_AGAIN

        return NextRun(AGENT, ask=forget, finish=finish, fail=fail)


class HasWork(Protocol):
    @property
    def work(self) -> Work: ...


@dataclass(frozen=True)
class Kept[I: HasWork]:
    """The part of the stored file of a feature that has its work. The feature can change it too, such as the order."""

    read: Callable[[], Collection[I]]
    write: Callable[..., object]  # Gets all work, and other fields of the file by their names. All in one step.


@dataclass(frozen=True)
class Instead[I: HasWork]:
    """What a feature stores in the place of work that is over, in one step."""

    new: I | None = None  # It needs a new id, because the agent is done with the old one. See `anew`.
    more: Mapping[str, object] = field(default_factory=dict)  # Other fields of the file.
    late: Callable[[], Mapping[str, object]] = dict  # Those that depend on what is in the file when it is written.


@dataclass(frozen=True)
class Traced:
    """See `Traces.keep`."""

    kind: Kind
    reads: Collection[str]
    as_of: int
    about: str = ""
    # What follows from the end can say something about this trace, so it goes to MLflow before that. After a stop in between,
    # it comes twice. All others go there once the end is stored.
    is_first: bool = False


@dataclass(frozen=True)
class Callbacks[I: HasWork]:
    """What a feature does with what comes back for one piece of its work, and what it stores in its place, if anything.
    All but `ask` runs in the loop, and can happen again after an `OSError` or a stop, with the same end."""

    log: Log  # Its lines have the id of the run.
    answered: Callable[[End], Instead[I] | None]  # Raises `RunFailedError` if the answer is worth nothing.
    again: Callable[[int, int], Instead[I] | None]  # Gets the new number of failures, and when the next try is due.
    give_up: Callable[[Why, int], Instead[I] | None]  # Gets the number of failures too.
    failures: Callable[[], int | None] = lambda: 0  # In a row, before this one. None if nobody needs the work any more.
    ask: Callable[[], End] | None = None  # In the thread of the run, if there is more to do than to hand over the work.
    on_end: Callable[[End], Why | None] = why_none  # First of all, for each end. Says why there is no answer.
    on_away: Callable[[], object] = lambda: None  # The agent went away in the middle. The same work goes there again.
    trace: Traced | None = None
    also_reads: Callable[[End], Collection[str]] = lambda end: ()  # What `trace` can't know before the end.


class WorkRequests[I: HasWork]:
    def __init__(self, agent: AgentLink, tries: Tries, kept: Kept[I] | None = None) -> None:
        """Without `kept`, the work isn't stored, and all of it has the same id: the agent forgets the one before first. Then a
        feature begins with new work after a stop, and also if the agent went away."""
        self._agent = agent
        self._tries = tries
        self._kept = kept
        self._running: set[str] = set()
        self._away_until = 0.0
        # Ends that a feature has used, and that aren't stored yet. Each one with what keeps its trace.
        self._used: dict[str, tuple[Instead[I], Callable[[], None]]] = {}
        agent.hold(lambda: [each.work.id for each in self._all])

    @property
    def _all(self) -> list[I]:
        return [*self._kept.read()] if self._kept else []

    # --- before a run ---

    @property
    def can_ask(self) -> bool:
        return self._agent.has_memory and self._agent.clock() >= self._away_until

    def due(self, at: float | None) -> float | None:
        """When work that is due at this time can really start. None if the loop comes here again before that."""
        return None if at is None or not self._agent.has_memory else max(at, self._away_until)

    def is_running(self, its: I) -> bool:
        return its.work.id in self._running

    @property
    def is_busy(self) -> bool:
        return bool(self._running)

    def add(self, *new: I, **more: Any) -> None:
        """`more`: other fields of the file, in the same step."""
        self._write([*self._all, *new], **more)

    def drop(self, its: I) -> None:
        """Nobody needs it any more. If the agent still works on it, it stops."""
        self._agent.is_over(its.work.id)
        self._write([each for each in self._all if each.work.id != its.work.id])

    def run(self, its: I, chat: int, callbacks: Callbacks[I]) -> NextRun:
        """`chat` is for the scheduler: see `NextRun`."""
        self._running.add(its.work.id)
        return NextRun(
            chat,
            ask=partial(self._ask, its, callbacks),
            finish=partial(self._finish, its, callbacks),
            fail=partial(self._fail, its, callbacks),
            log=callbacks.log,
        )

    def _ask(self, its: I, callbacks: Callbacks[I]) -> End:
        """In the thread of the run."""
        client = self._agent.client
        if self._kept is None:
            client.forget(its.work.id)
        end = callbacks.ask() if callbacks.ask else client.do(its.work, lambda event: None)
        if self._kept is None:
            with suppress(AgentAwayError):  # What it said counts. The next one takes the place of what is left there.
                client.forget(its.work.id)
        return end

    # --- the end of a run ---

    def _finish(self, its: I, callbacks: Callbacks[I], end: End, is_bug: bool = False) -> None:
        number = its.work.id
        if number not in self._used:  # Else only the disk was full, and a failure must not count twice.
            why = callbacks.on_end(end) or (Why.UNUSABLE if is_bug else None)
            keep_trace = self._trace_of(callbacks, end, why)
            if callbacks.trace and callbacks.trace.is_first:
                keep_trace()
            self._used[number] = self._use(callbacks, end, why) or Instead(), keep_trace
        (instead, keep_trace), there = self._used[number], self._all
        if any(each.work.id == number for each in there):  # Else it was dropped during the run.
            self._agent.is_over(number)  # Before it leaves the file. After a stop in between, nobody would know the id.
            new = [instead.new if each.work.id == number else each for each in there]
            self._write([each for each in new if each], **instead.more, **instead.late())
        keep_trace()  # `Traces` takes each one only once.
        del self._used[number]
        self._running.discard(number)

    def _trace_of(self, callbacks: Callbacks[I], end: End, why: Why | None) -> Callable[[], None]:
        """Call it to keep the trace. What it has is from now, before anything of the end is stored."""
        if (its := callbacks.trace) is None:
            return lambda: None
        said, reads = why.value if why else "", [*its.reads, *callbacks.also_reads(end)]
        return partial(self._agent.traces.keep, its.kind, callbacks.log.run_id, end, said, reads, its.as_of, its.about)

    def _use(self, callbacks: Callbacks[I], end: End, why: Why | None) -> Instead[I] | None:
        health = self._agent.health
        if why:
            health.failed(RunFailedError(why, stats_of(end)), callbacks.log)
            return self._after(why, callbacks)
        if end.steps or end.cost:  # Else Claude had nothing to do with it.
            health.answered()
        try:
            return callbacks.answered(end)
        except RunFailedError as worthless:
            health.no_good(callbacks.log)
            return self._after(worthless.why, callbacks)

    def _after(self, why: Why | None, callbacks: Callbacks[I]) -> Instead[I] | None:
        if (before := callbacks.failures()) is None:
            return None
        follows = after_failure(why, before, self._tries)
        if why and follows.then is Then.GIVE_UP:
            return callbacks.give_up(why, follows.failures)
        instead = callbacks.again(follows.failures, int(self._agent.clock()) + follows.seconds)
        callbacks.log.event(E.RUN_WAITS, seconds=follows.seconds)
        return instead

    def _fail(self, its: I, callbacks: Callbacks[I], error: BaseException) -> None:
        if not isinstance(error, AgentAwayError):  # A bug.
            self._finish(its, callbacks, End(why=Reason.FAILED), is_bug=True)
            return
        callbacks.on_away()
        if self._kept:  # The same work goes there again. All others wait too, because they would find nobody either.
            self._away_until = self._agent.clock() + after_failure(AGENT_AWAY, 0, self._tries).seconds
        else:
            self._after(AGENT_AWAY, callbacks)
        self._running.discard(its.work.id)

    def _write(self, its: Sequence[I], **more: Any) -> None:
        if self._kept:
            self._kept.write(its, **more)


def anew[W: Sent](work: W, **values: Any) -> W:
    """The same work with a new id, because the agent is done with the old one."""
    return work.model_copy(update={"id": new_id(), **values})


def run_of(work: Work) -> str:
    """Its code in the log. What the agent proposes in this work has it too, so that what became of it gets on its trace."""
    return work.id[:6]
