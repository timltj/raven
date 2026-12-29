"""The digest waits until the owner has sent and tapped nothing for 10 minutes. What it says is in `cards/test_inbox.py`."""

import pytest

from tests.raven.cards.test_inbox import digests
from tests.raven.world import MIRA, World


@pytest.mark.parametrize("does", ["types", "taps", "sends a file"])
def test_it_waits_until_the_owner_is_quiet_for_10_minutes(world: World, does: str) -> None:
    world.draft("yo")
    world.go("2026-12-26 20:55")
    if does == "types":
        world.types("what's up?")
    elif does == "taps":
        world.tap("Say what to change")
    else:
        world.gives_file(b"made up", "a.txt")
    world.go("2026-12-26 21:04")
    assert digests(world) == []
    world.go("2026-12-26 21:05")
    assert len(digests(world)) == 1


def test_each_new_message_starts_the_10_minutes_again_also_after_a_restart(world: World) -> None:
    world.draft("yo")
    for minute in (2, 10, 18):
        world.at(f"2026-12-26 21:{minute:02}")
        world.types("/inbox")
    world.start()
    world.go("2026-12-26 21:27")
    assert digests(world) == []
    world.go("2026-12-26 21:28")
    assert len(digests(world)) == 1


def test_it_is_left_out_if_the_owner_isnt_quiet_before_midnight(world: World) -> None:
    world.draft("yo")
    for minute in range(0, 180, 9):
        world.at(f"2026-12-26 {21 + minute // 60}:{minute % 60:02}")
        world.types("/inbox")
    world.at("2026-12-26 23:59")
    world.types("/inbox")
    for later in ("2026-12-27 00:09", "2026-12-27 08:00", "2026-12-27 20:59"):
        world.go(later)
        assert digests(world) == []
    world.go("2026-12-27 21:00")
    assert len(digests(world)) == 1


def test_what_happens_in_the_chats_doesnt_hold_it_back(world: World) -> None:
    """Only the chat with the bot has to be quiet, and nobody else can keep the digest away."""
    world.draft("yo")
    world.at("2026-12-26 21:00")
    world.claude.will("omw")
    world.writes(MIRA, "and?")
    world.tell_bot("hi", sender=6666)
    world.settle()
    assert len(digests(world)) == 1


def test_a_change_of_auto_delete_is_no_message_of_the_owner(world: World) -> None:
    """Telegram reports it like something that they sent, but without a word."""
    world.draft("yo")
    world.at("2026-12-26 21:00")
    before = len(world.told)
    world.push_to_bot(message_auto_delete_timer_changed={"message_auto_delete_time": 86400})
    world.settle()
    assert len(digests(world)) == 1 and len(world.told) == before + 1  # And no help.
