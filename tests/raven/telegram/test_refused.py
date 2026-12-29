"""A message to the owner that Telegram will never take stops nothing else. After any other error, it comes again."""

import pytest

from raven.core.events import Why
from raven.telegram.api import TelegramRejected
from tests.raven.world import MIRA, World


def test_a_refused_digest_holds_up_nothing_and_the_one_of_yesterday_goes(world: World) -> None:
    world.draft("yo")
    world.go("2026-12-26 21:00")
    assert any(text.startswith("Today") for text in world.told)
    world.telegram.never_takes = "Today"
    world.go("2026-12-27 21:00")
    assert not any(text.startswith("Today") for text in world.told) and world.events("message_refused")
    assert len(world.events("digest_told")) == 2 and world.telegram.waits[-1] > 0
    world.owner_writes(MIRA, "hey")  # So her card must go.
    world.settle()
    assert world.cards() == []


def test_a_refused_message_about_trouble_holds_up_nothing(world: World) -> None:
    world.telegram.never_takes = "Claude's service"
    world.claude.will_fail(Why.SERVICE_DOWN)
    world.draft("yo")
    assert len(world.events("message_refused")) == 1
    world.wait(5 * 60)
    assert world.cards() and world.events("trouble_over")


@pytest.mark.parametrize("code", [403, 429])
def test_after_another_error_the_message_comes_again(world: World, code: int) -> None:
    world.telegram.fail["sendMessage"] = TelegramRejected(code)
    world.agent.sdk.will("You play go.")
    world.types("what do I play?")
    world.draft("yo")
    assert "You play go." not in world.told and not world.cards()
    del world.telegram.fail["sendMessage"]
    world.settle()
    assert "You play go." in world.told and world.cards() and not world.events("message_refused", "card_refused")
