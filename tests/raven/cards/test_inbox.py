"""Who's waiting: `/inbox` at any time, and the digest at 21:00. Both work without Claude."""

import pytest

from raven.core.events import Why
from tests.raven.cards import asks, card
from tests.raven.world import MIRA, MIRA_TWO, OWEN, PRIYA, World

EVENING = "2026-12-26 21:00"


def inbox(world: World) -> list[str]:
    """The names that the owner can tap, and the arrows."""
    world.types("/inbox")
    return names(world)


def names(world: World) -> list[str]:
    [page] = [each for each in world.telegram.bot_chat.values() if each["text"].startswith(("Who's waiting", "Nobody"))]
    labels = [button["text"] for row in page["markup"]["inline_keyboard"] for button in row]
    assert labels.pop() == "‹ Help"
    return labels


def digests(world: World) -> list[str]:
    return [text for text in world.told if text.startswith("Today")]


def three_wait(world: World) -> None:
    world.draft("yo", person=OWEN)
    world.now += 3600
    world.claude.will("omw", urgent=True)
    world.writes(MIRA, "im locked out")
    world.settle()
    world.wait(5)
    world.claude.will_see_no_need_to_reply()
    world.writes(PRIYA, "ok")
    world.settle()
    world.wait(5)


def test_the_inbox_names_who_waits_the_urgent_first_and_since_when(world: World) -> None:
    three_wait(world)
    world.now += 3600
    assert inbox(world) == ["Urgent: Mira, 1 h", "Owen, 2 h"]
    world.owner_writes(MIRA, "omw")
    world.settle()
    assert inbox(world) == ["Owen, 2 h"]
    world.owner_writes(OWEN, "yo")
    world.settle()
    assert inbox(world) == [] and any(text.startswith("Nobody's waiting") for text in world.told)


def test_a_draft_that_only_the_owner_wants_has_no_time(world: World) -> None:
    world.owner_writes(OWEN, "yo")
    world.settle()
    asks(world, card(world, OWEN, "running late"), text="tell owen I'm late")
    assert inbox(world) == ["Owen"]


def test_the_inbox_and_the_status_work_at_the_plan_limit(world: World) -> None:
    world.claude.will_fail(Why.PLAN_LIMIT, times=9)
    world.writes(MIRA, "hi")
    world.settle()
    world.wait(5)
    asked = len(world.claude.requests)
    assert inbox(world) == ["Mira, less than 1 min"]  # Claude hasn't looked at it yet.
    world.tell_bot("/status")
    world.settle()
    assert any(text.startswith("Claude's limit is reached\n") for text in world.told)
    assert len(world.claude.requests) == asked


def test_a_long_inbox_has_pages_and_the_digest_says_how_many_are_left(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("raven.cards.inbox.ROOM", 100)  # As with well over a hundred people in a real message.
    for person in range(3000, 3017):
        world.writes(person, "hi")
    world.settle()
    first = inbox(world)
    assert len(first) == 8 + 2 and first[-2:] == ["1/3", "Next ›"]
    world.tap("Next ›")
    second = names(world)
    assert second[-3:] == ["‹ Back", "2/3", "Next ›"] and not {*first[:8]} & {*second[:8]}
    world.claude.will_fail(Why.PLAN_LIMIT, times=9)
    world.go(EVENING)
    [text] = digests(world)
    left = int(text.split("and ")[-1].split()[0])
    assert left + text.count(", 7 h") == 17 and 0 < left < 17


def test_a_tap_on_a_name_brings_the_card_as_the_newest_message(world: World) -> None:
    world.telegram.packs["PACK"] = {
        "name": "PACK",
        "title": "x",
        "stickers": [{"file_id": "CAT", "file_unique_id": "cat", "type": "regular", "emoji": "🐱"}],
    }
    world.push(
        "message",
        {**world.message(1001, 1001), "sticker": {"set_name": "PACK", "emoji": "🐱", "file_id": "CAT"}},
    )
    world.settle()
    world.claude.will("yo", sticker="🐱")
    world.writes(MIRA, "hi")
    world.settle()
    world.wait(5)
    world.draft("hey", person=OWEN)
    old = world.button("Say what to change")
    inbox(world)
    world.telegram.sounds.clear()
    world.tap("Mira")
    assert world.own_part().startswith("Draft for Mira") and world.told[-2] == "STICKER CAT"
    assert len(world.cards()) == 1 and world.told.count("STICKER CAT") == 1 and not world.telegram.sounds
    assert old[0] in world.telegram.bot_chat  # The card of Owen stays where it is.
    world.tap("Send")
    assert world.got() == ["yo", "CAT"]
    world.press(max(world.telegram.bot_chat), f"card:{MIRA}")
    world.settle()
    assert "There is no card" in world.telegram.toasts[-1]


def test_the_digest_at_2100_names_who_waits_and_which_chats_have_new_memories(world: World) -> None:
    three_wait(world)
    memory = "Her cat is Biscuit (the person wrote it, 26 Dec 2026)"
    world.agent.sdk.learns_with = lambda side: {"memory": memory if "locked out" in side.text else "", "gone": []}
    world.go("2026-12-26 20:59")
    assert digests(world) == []
    assert "agent_learned" in str(world.log)
    asked = len(world.claude.requests)
    world.go(EVENING)
    [text] = digests(world)
    assert text == "Today\n\nUrgent\nMira, 5 h\n\nNeeds a reply\nOwen, 7 h\n\nNew in my memory\nMira"
    assert len(world.claude.requests) == asked
    world.go("2026-12-26 22:00")
    world.start()
    world.go("2026-12-26 22:30")
    assert digests(world) == [text] and len(world.events("digest_told")) == 1
    world.go("2026-12-27 21:00")
    assert len(digests(world)) == 1 and "New in my memory" not in digests(world)[0]  # The new one took its place.


def test_no_digest_comes_if_nobody_waits_and_nothing_is_new(world: World) -> None:
    world.draft("yo")
    world.go(EVENING)
    assert len(digests(world)) == 1
    world.owner_writes(MIRA, "hey")
    world.go("2026-12-27 21:00")
    assert digests(world) == []


def test_a_digest_that_the_mac_slept_through_comes_on_the_same_evening_and_never_at_night(world: World) -> None:
    world.draft("yo", person=MIRA_TWO)
    world.go("2026-12-27 01:00")
    assert digests(world) == []
    world.go("2026-12-27 23:10")
    assert len(digests(world)) == 1
