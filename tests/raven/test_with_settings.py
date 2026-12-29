"""What each setting changes for the owner. The names and the checks are in `test_settings.py`."""

from collections.abc import Callable
from datetime import datetime
from zoneinfo import ZoneInfo

import pytest

from tests.raven.world import MIRA, OWEN, PRIYA, World

Give = Callable[..., World]


@pytest.fixture
def give(world: World) -> Give:
    """The app starts again with these settings."""

    def restart(**settings: str) -> World:
        world.settings = settings
        world.start()
        world.settle()
        return world

    return restart


def digests(world: World) -> list[str]:
    return [text for text in world.told if text.startswith("Today")]


def writes(world: World, person: int = MIRA, text: str = "hi") -> None:
    world.writes(person, text)
    world.settle()


def test_a_draft_comes_after_so_many_quiet_seconds(give: Give) -> None:
    world = give(QUIET_SECONDS="30")
    writes(world)
    world.wait(29)
    assert world.claude.requests == []
    world.wait(1)
    assert world.cards()


def test_so_many_messages_are_kept(give: Give) -> None:
    world = give(MESSAGES_KEPT="20")
    for number in range(25):
        world.writes(MIRA, f"word{number}")
    world.settle()
    world.wait(5)
    assert (world.data / f"chats/{MIRA}/history.jsonl").read_text().count("word") == 20
    assert (world.data / f"history/{MIRA}.jsonl").read_text().count("word") == 20


def test_the_digest_comes_at_its_hour_and_not_without_one(give: Give) -> None:
    world = give(DIGEST="18")
    world.draft()
    world.go("2026-12-26 17:59")
    assert digests(world) == []
    world.go("2026-12-26 18:00")
    assert len(digests(world)) == 1
    give(DIGEST="off")
    assert digests(world) == []
    world.go("2026-12-27 23:00")
    assert digests(world) == []


def test_a_night_can_go_over_midnight_and_a_digest_in_it_is_silent(give: Give) -> None:
    world = give(NIGHT="22-7", DIGEST="23")
    for when, person, rings in (
        ("2026-12-26 21:59", MIRA, True),
        ("2026-12-26 22:00", OWEN, False),
        ("2026-12-27 06:59", PRIYA, False),
    ):
        world.go(when)
        world.telegram.sounds.clear()
        world.draft(person=person)
        assert bool(world.telegram.sounds) is rings, when
    world.go("2026-12-27 23:00")
    assert digests(world) and not [text for text in world.telegram.sounds if text.startswith("Today")]


def test_without_a_night_every_card_makes_a_sound(give: Give) -> None:
    world = give(NIGHT="off")
    world.go("2026-12-27 03:00")
    world.telegram.sounds.clear()
    world.draft()
    assert world.telegram.sounds


def test_every_time_is_in_the_zone_of_the_settings(give: Give) -> None:
    world = give(TIME_ZONE="America/New_York")
    # The clocks go back in this night, so the day has 25 hours.
    world.now = datetime(2027, 11, 7, 23, 30, tzinfo=ZoneInfo("America/New_York")).timestamp()
    writes(world, text="late word")
    world.wait(5)
    assert world.claude.requests[-1].data["messages"][-1]["at"] == "Sun 07 Nov 2027, 23:30"
    assert world.log[-1].startswith("2027-11-07 23:30:05 ")


def test_the_log_begins_at_its_lowest_severity(give: Give) -> None:
    world = give(LOG="WARNING")
    world.log.clear()
    world.draft()
    assert world.log == []
