"""What follows from a failure: when the same work goes to the agent again, and when a feature gives up."""

import pytest

from raven.agent.ends import AGENT_AWAY, Follows, Then, Tries, after_failure
from raven.core.events import Why

DRAFT = Tries(most=3, after_away=10, if_declined=False)
CORRECTION = Tries(most=None, after_away=5)
STICKERS = Tries(most=2, after_away=300, after_one=300)


@pytest.mark.parametrize("before", [0, 2, 99])
@pytest.mark.parametrize(
    "why",
    [Why.PLAN_LIMIT, Why.SERVICE_DOWN, Why.TOKEN_REFUSED, Why.MODEL_REFUSED],
)
def test_while_nothing_can_work_it_waits_five_minutes_and_that_is_no_failure(why: Why, before: int) -> None:
    for tries in (DRAFT, CORRECTION, STICKERS):
        assert after_failure(why, before, tries) == Follows(Then.WAIT, before, 300)


@pytest.mark.parametrize("before", [0, 2, 99])
def test_an_agent_that_is_away_is_no_failure_either(before: int) -> None:
    assert after_failure(AGENT_AWAY, before, DRAFT) == Follows(Then.AGAIN, before, 10)
    assert after_failure(AGENT_AWAY, before, CORRECTION) == Follows(Then.AGAIN, before, 5)


def test_a_failure_of_its_own_comes_again_after_a_minute_until_there_were_too_many() -> None:
    assert after_failure(Why.UNUSABLE, 0, DRAFT) == Follows(Then.AGAIN, 1, 60)
    assert after_failure(Why.UNUSABLE, 1, DRAFT) == Follows(Then.AGAIN, 2, 60)
    assert after_failure(Why.UNUSABLE, 2, DRAFT) == Follows(Then.GIVE_UP, 3)
    assert after_failure(Why.UNUSABLE, 0, STICKERS) == Follows(Then.AGAIN, 1, 300)
    assert after_failure(Why.UNUSABLE, 1, STICKERS) == Follows(Then.GIVE_UP, 2)


def test_what_has_to_be_done_is_never_given_up() -> None:
    assert after_failure(Why.UNUSABLE, 99, CORRECTION) == Follows(Then.AGAIN, 100, 60)


def test_what_claude_declines_comes_again_only_if_that_can_help() -> None:
    assert after_failure(Why.DECLINED, 0, DRAFT) == Follows(Then.GIVE_UP, 1)
    assert after_failure(Why.DECLINED, 0, STICKERS) == Follows(Then.AGAIN, 1, 300)
    assert after_failure(Why.DECLINED, 0, CORRECTION) == Follows(Then.AGAIN, 1, 60)
