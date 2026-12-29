"""What the end of some work says, in the words of the bot, and what follows from a failure."""

from dataclasses import dataclass
from enum import Enum, auto

from raven.agent.health import RETRY_ALL, STOPS_ALL, Stats
from raven.core.clock import MINUTE
from raven.core.events import Why
from raven_interface.events import End, Reason

WHY = {
    Reason.PLAN_LIMIT: Why.PLAN_LIMIT,
    Reason.SERVICE_DOWN: Why.SERVICE_DOWN,
    Reason.TOKEN_REFUSED: Why.TOKEN_REFUSED,
    Reason.MODEL_REFUSED: Why.MODEL_REFUSED,
    Reason.DECLINED: Why.DECLINED,
    Reason.FAILED: Why.UNUSABLE,
    Reason.PROXY_REFUSED: Why.UNUSABLE,
}
AGENT_AWAY = None  # In place of a `Why`: Claude gave no answer, because nobody asked it.


def stats_of(end: End) -> Stats:
    return Stats(seconds=end.seconds, steps=end.steps, cost=end.cost)


def why_none(end: End) -> Why | None:
    """Why there is no answer. None if all went well."""
    return WHY.get(end.why, Why.UNUSABLE) if end.why else None


@dataclass(frozen=True)
class Tries:
    """How often a feature asks for the same, and how many seconds it waits in between."""

    most: int | None  # Failures in a row. With None, it never gives up.
    after_away: int
    after_one: int = MINUTE  # After a failure that says nothing about other work.
    if_declined: bool = True  # Ask again for what Claude declined.


class Then(Enum):
    AGAIN = auto()
    WAIT = auto()  # Nothing can work now, whatever it is.
    GIVE_UP = auto()


@dataclass(frozen=True)
class Follows:
    then: Then
    failures: int  # In a row, with this one if it counts.
    seconds: int = 0  # Until the next try.


def after_failure(why: Why | None, failures: int, tries: Tries) -> Follows:
    """`why` can be `AGENT_AWAY`. `failures` are the ones in a row before this one."""
    if why is AGENT_AWAY:
        return Follows(Then.AGAIN, failures, tries.after_away)
    if why in STOPS_ALL:
        return Follows(Then.WAIT, failures, RETRY_ALL)
    failures += 1
    if (tries.most is not None and failures >= tries.most) or (why is Why.DECLINED and not tries.if_declined):
        return Follows(Then.GIVE_UP, failures)
    return Follows(Then.AGAIN, failures, tries.after_one)
