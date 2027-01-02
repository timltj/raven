"""What each setting changes for the owner. The names and the checks are in `test_settings.py`."""

from collections.abc import Callable
from datetime import datetime
from zoneinfo import ZoneInfo

import pytest

from tests.raven.harness import MIRA, OWEN, PRIYA, Harness

Give = Callable[..., Harness]


@pytest.fixture
def give(harness: Harness) -> Give:
    """The app starts again with these settings."""

    def restart(**settings: str) -> Harness:
        harness.settings = settings
        harness.start()
        harness.settle()
        return harness

    return restart


def digests(harness: Harness) -> list[str]:
    return [text for text in harness.told if text.startswith("Today")]


def writes(harness: Harness, person: int = MIRA, text: str = "hi") -> None:
    harness.writes(person, text)
    harness.settle()


def test_a_draft_comes_after_so_many_quiet_seconds(give: Give) -> None:
    harness = give(QUIET_SECONDS="30")
    writes(harness)
    harness.wait(29)
    assert harness.claude.requests == []
    harness.wait(1)
    assert harness.cards()


def test_so_many_messages_are_kept(give: Give) -> None:
    harness = give(MESSAGES_KEPT="20")
    for number in range(25):
        harness.writes(MIRA, f"word{number}")
    harness.settle()
    harness.wait(5)
    for path in (f"chats/{MIRA}/history.jsonl", f"history/{MIRA}.jsonl"):
        assert 18 <= (harness.data / path).read_text().count("word") <= 20


def test_the_digest_comes_at_its_hour_and_not_without_one(give: Give) -> None:
    harness = give(DIGEST="18")
    harness.draft()
    harness.go("2026-12-26 17:59")
    assert digests(harness) == []
    harness.go("2026-12-26 18:00")
    assert len(digests(harness)) == 1
    give(DIGEST="off")
    assert digests(harness) == []
    harness.go("2026-12-27 23:00")
    assert digests(harness) == []


@pytest.mark.parametrize(
    ("changed_at", "none_at", "comes_at"),
    [
        ("2026-12-26 18:30", "2026-12-26 21:00", "2026-12-27 21:00"),  # That day had one already.
        ("2026-12-27 12:00", "2026-12-27 20:59", "2026-12-27 21:00"),
    ],
)
def test_a_later_hour_for_the_digest_brings_no_second_one(
    give: Give, changed_at: str, none_at: str, comes_at: str
) -> None:
    harness = give(DIGEST="18")
    harness.draft()
    harness.go("2026-12-26 18:00")
    harness.at(changed_at)
    harness = give(DIGEST="21")
    harness.settle()
    harness.go(none_at)
    assert len(harness.events("digest_told")) == 1
    harness.go(comes_at)
    assert len(harness.events("digest_told")) == 2


def test_a_day_with_25_hours_has_one_digest(give: Give) -> None:
    harness, berlin = give(TIME_ZONE="Europe/Berlin"), ZoneInfo("Europe/Berlin")
    harness.draft()
    for day, hour, minute, told in ((30, 21, 0, 1), (31, 20, 59, 1), (31, 21, 0, 2)):
        harness.now = datetime(2027, 10, day, hour, minute, tzinfo=berlin).timestamp()
        harness.settle()
        assert len(harness.events("digest_told")) == told


def test_a_night_can_go_over_midnight_and_a_digest_in_it_is_silent(give: Give) -> None:
    harness = give(NIGHT="22-7", DIGEST="23")
    for when, person, rings in (
        ("2026-12-26 21:59", MIRA, True),
        ("2026-12-26 22:00", OWEN, False),
        ("2026-12-27 06:59", PRIYA, False),
    ):
        harness.go(when)
        harness.telegram.sounds.clear()
        harness.draft(person=person)
        assert bool(harness.telegram.sounds) is rings, when
    harness.go("2026-12-27 23:00")
    assert digests(harness) and not [text for text in harness.telegram.sounds if text.startswith("Today")]


def test_every_time_is_in_the_zone_of_the_settings(give: Give) -> None:
    harness = give(TIME_ZONE="America/New_York")
    # The clocks go back in this night, so the day has 25 hours.
    harness.now = datetime(2027, 11, 7, 23, 30, tzinfo=ZoneInfo("America/New_York")).timestamp()
    writes(harness, text="late word")
    harness.wait(5)
    assert harness.claude.requests[-1].data["messages"][-1]["at"] == "Sun 07 Nov 2027, 23:30"
    assert harness.log[-1].startswith("2027-11-07 23:30:05 ")
