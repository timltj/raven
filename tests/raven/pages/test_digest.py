"""The digest waits until the owner has sent and tapped nothing for 10 minutes. What it says is in `cards/test_inbox.py`."""

import pytest

from tests.raven.cards.test_inbox import digests
from tests.raven.harness import MIRA, Harness


@pytest.mark.parametrize("does", ["types", "taps"])
def test_it_waits_until_the_owner_is_quiet_for_10_minutes(harness: Harness, does: str) -> None:
    harness.draft("yo")
    harness.go("2026-12-26 20:55")
    if does == "types":
        harness.types("what's up?")
    else:
        harness.tap("Say what to change")
    harness.go("2026-12-26 21:04")
    assert digests(harness) == []
    harness.go("2026-12-26 21:05")
    assert len(digests(harness)) == 1


def test_each_new_message_starts_the_10_minutes_again_also_after_a_restart(harness: Harness) -> None:
    harness.draft("yo")
    for minute in (2, 10, 18):
        harness.at(f"2026-12-26 21:{minute:02}")
        harness.types("/inbox")
    harness.start()
    harness.go("2026-12-26 21:27")
    assert digests(harness) == []
    harness.go("2026-12-26 21:28")
    assert len(digests(harness)) == 1


@pytest.mark.parametrize("why", ["the owner is not quiet", "the host sleeps"])
def test_a_digest_that_could_not_come_before_midnight_comes_after_the_night(harness: Harness, why: str) -> None:
    harness.draft("yo")
    harness.go("2026-12-26 21:00")
    if why == "the owner is not quiet":
        for minute in range(0, 180, 9):
            harness.at(f"2026-12-27 {21 + minute // 60}:{minute % 60:02}")
            harness.types("/inbox")
    for when, told in (
        ("2026-12-28 00:30", 1),
        ("2026-12-28 07:59", 1),
        ("2026-12-28 08:00", 2),
        ("2026-12-28 20:59", 2),
        ("2026-12-28 21:00", 3),  # The late one doesn't take the place of this one.
    ):
        harness.go(when)
        assert len(harness.events("digest_told")) == told, when


def test_after_some_days_away_one_digest_comes_and_not_one_for_each_day(harness: Harness) -> None:
    harness.draft("yo")
    harness.go("2026-12-26 21:00")
    for later in ("2026-12-30 09:00", "2026-12-30 09:30", "2026-12-30 20:59"):
        harness.go(later)
        assert len(harness.events("digest_told")) == 2


def test_a_new_raven_has_missed_no_digest(harness: Harness) -> None:
    harness.draft("yo")
    harness.go("2026-12-26 20:59")
    assert digests(harness) == [] and harness.events("digest_told") == []


def test_what_happens_in_the_chats_doesnt_hold_it_back(harness: Harness) -> None:
    """Only the chat with the bot has to be quiet, and nobody else can keep the digest away."""
    harness.draft("yo")
    harness.at("2026-12-26 21:00")
    harness.claude.will("omw")
    harness.writes(MIRA, "and?")
    harness.tell_bot("hi", sender=6666)
    harness.settle()
    assert len(digests(harness)) == 1
