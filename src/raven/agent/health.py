"""If Claude works now, and what the end of a run says about it. In memory only: after a start, nobody knows until the first
run."""

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from raven.agent.traces.trace import Refused
from raven.core import events as E
from raven.core.clock import MINUTE
from raven.core.events import Why
from raven.core.log import Log
from raven.telegram.rich_text import RichText, code, lines, plain, title


@dataclass(frozen=True)
class Stats:
    """For the log."""

    seconds: float = 0.0
    steps: int = 0
    cost: float = 0.0  # Of this run, in dollars at list price.

    @property
    def took(self) -> dict[str, Any]:
        """The fields of the event at the end of a run, however it ended. What nobody knows is 0."""
        return {"seconds": self.seconds, "steps": self.steps, "cost": self.cost}


class RunFailedError(Exception):
    """A run gave no answer."""

    def __init__(self, why: Why, stats: Stats | None = None) -> None:
        super().__init__(why.value)
        self.why = why
        self.stats = stats or Stats()


@dataclass(frozen=True)
class Problem:
    """Why no run can succeed, for the owner: what it is, and then what happens to their drafts and what they can do."""

    title: str
    text: RichText

    @property
    def told(self) -> RichText:
        return lines(title(self.title), self.text)


# No run can succeed until these are over. All other reasons are about one run.
STOPS_ALL = {
    Why.PLAN_LIMIT: Problem(
        "Claude's limit is reached",
        plain(
            "It is the limit of your plan or API key, or the key has no credit left. Drafts and answers wait, and come "
            "by themselves after that."
        ),
    ),
    Why.SERVICE_DOWN: Problem(
        "Claude's service doesn't work now",
        plain("Drafts and answers wait, and come by themselves when it works again."),
    ),
    Why.TOKEN_REFUSED: Problem(
        "Claude doesn't accept the token or key",
        "Drafts and answers wait. Run "
        + code("claude setup-token")
        + " in Terminal, or make a new key at platform.claude.com. Put it in "
        + code(".env")
        + ", then run "
        + code("./raven start")
        + ".",
    ),
    Why.MODEL_REFUSED: Problem(
        "Claude doesn't accept the model",
        plain(
            "Your plan doesn't have it. Choose another one in /settings. Then the drafts and answers come by themselves."
        ),
    ),
}
# Beside these: the agent itself can't be reached.
IS_AWAY = lines(
    title("I can't work right now"),
    "I keep trying. New drafts and your answers come by themselves, so you don't need to type anything again.",
)
RETRY_ALL = 5 * MINUTE  # While no run can succeed.


class Health:
    def __init__(
        self, clock: Callable[[], float], tell_trace: Callable[[Refused], object] = lambda refused: None
    ) -> None:
        """`tell_trace` hears of each run that failed, and must not wait for anything."""
        self._tell_trace = tell_trace
        self._clock = clock
        self._heard_at: int | None = None  # When a run last ended.
        self.answered_at: int | None = None  # When one last ended well.
        self.problem: Why | None = None  # The latest one of `STOPS_ALL`.

    @property
    def is_known(self) -> bool:
        """False from a start until the first run ends."""
        return self._heard_at is not None

    # --- the end of a run, whatever it was for. `log` is the one of the run ---

    def answered(self) -> None:
        """Claude gave an answer."""
        self._heard_at = self.answered_at = int(self._clock())
        self.problem = None

    def failed(self, error: BaseException, log: Log) -> tuple[Why, bool]:
        """It gave none. Returns why, and if no other run can succeed now."""
        failed = error if isinstance(error, RunFailedError) else RunFailedError(Why.UNUSABLE)
        self._tell_trace(Refused(log.run_id, failed.why))
        if self._stops_all(failed.why, log, failed.stats):
            return failed.why, True
        log.event(E.RUN_FAILED, why=failed.why, **failed.stats.took)
        return failed.why, False

    def no_good(self, log: Log) -> None:
        """Claude works, and its answer had the right form, but it is worth nothing."""
        log.event(E.RUN_FAILED, why=Why.UNUSABLE)
        self._tell_trace(Refused(log.run_id, Why.UNUSABLE))

    def _stops_all(self, why: Why, log: Log, stats: Stats) -> bool:
        if why not in STOPS_ALL:
            return False
        self._heard_at = int(self._clock())
        self.problem = why
        log.event(E.CLAUDE_UNAVAILABLE, why=why, **stats.took)
        return True
