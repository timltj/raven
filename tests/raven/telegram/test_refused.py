"""A message to the owner that Telegram will never take stops nothing else. After any other error, it comes again."""

from raven.telegram.api import TelegramRejectedError
from tests.raven.harness import MIRA, Harness


def test_a_refused_digest_holds_up_nothing_and_the_one_of_yesterday_goes(harness: Harness) -> None:
    harness.draft("yo")
    harness.go("2026-12-26 21:00")
    assert any(text.startswith("Today") for text in harness.told)
    harness.telegram.never_takes = "Today"
    harness.go("2026-12-27 21:00")
    assert not any(text.startswith("Today") for text in harness.told) and harness.events("message_refused")
    assert len(harness.events("digest_told")) == 2 and harness.telegram.waits[-1] > 0
    harness.owner_writes(MIRA, "hey")  # So her card must go.
    harness.settle()
    assert harness.cards() == []


def test_after_another_error_the_message_comes_again(harness: Harness) -> None:
    harness.telegram.fail["sendMessage"] = TelegramRejectedError(429)
    harness.agent.sdk.will("You play go.")
    harness.types("what do I play?")
    harness.draft("yo")
    assert "You play go." not in harness.told and not harness.cards()
    del harness.telegram.fail["sendMessage"]
    harness.settle()
    assert "You play go." in harness.told and harness.cards() and not harness.events("message_refused", "card_refused")
