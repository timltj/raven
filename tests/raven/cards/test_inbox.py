"""Who's waiting: `/inbox` at any time, and the digest at 21:00. Both work without Claude."""

import pytest

from raven.core.events import Why
from tests.raven.cards import asks, card
from tests.raven.harness import MIRA, MIRA_TWO, OWEN, PRIYA, Harness

EVENING = "2026-12-26 21:00"


def inbox(harness: Harness) -> list[str]:
    """The names that the owner can tap, and the arrows."""
    harness.types("/inbox")
    return names(harness)


def names(harness: Harness) -> list[str]:
    [page] = [
        each for each in harness.telegram.bot_chat.values() if each["text"].startswith(("Who's waiting", "Nobody"))
    ]
    labels = [button["text"] for row in page["markup"]["inline_keyboard"] for button in row]
    assert labels.pop() == "‹ Help"
    return labels


def digests(harness: Harness) -> list[str]:
    return [text for text in harness.told if text.startswith("Today")]


def three_wait(harness: Harness) -> None:
    harness.draft("yo", person=OWEN)
    harness.now += 3600
    harness.claude.will("omw", urgent=True)
    harness.writes(MIRA, "im locked out")
    harness.settle()
    harness.wait(5)
    harness.claude.will_see_no_need_to_reply()
    harness.writes(PRIYA, "ok")
    harness.settle()
    harness.wait(5)


def test_the_inbox_names_who_waits_the_urgent_first_and_since_when(harness: Harness) -> None:
    three_wait(harness)
    harness.now += 3600
    assert inbox(harness) == ["Urgent: Mira, 1 h", "Owen, 2 h"]
    harness.owner_writes(MIRA, "omw")
    harness.settle()
    assert inbox(harness) == ["Owen, 2 h"]
    harness.owner_writes(OWEN, "yo")
    harness.settle()
    assert inbox(harness) == [] and any(text.startswith("Nobody's waiting") for text in harness.told)


def test_a_draft_that_only_the_owner_wants_has_no_time(harness: Harness) -> None:
    harness.owner_writes(OWEN, "yo")
    harness.settle()
    asks(harness, card(harness, OWEN, "running late"), text="tell owen I'm late")
    assert inbox(harness) == ["Owen"]


def test_the_inbox_and_the_status_work_at_the_plan_limit(harness: Harness) -> None:
    harness.claude.will_fail(Why.PLAN_LIMIT, times=9)
    harness.writes(MIRA, "hi")
    harness.settle()
    harness.wait(5)
    asked = len(harness.claude.requests)
    assert inbox(harness) == ["Mira, less than 1 min"]  # Claude hasn't looked at it yet.
    harness.tell_bot("/status")
    harness.settle()
    assert any(text.startswith("Claude's limit is reached\n") for text in harness.told)
    assert len(harness.claude.requests) == asked


def test_a_long_inbox_has_pages_and_the_digest_says_how_many_are_left(
    harness: Harness, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("raven.cards.inbox.ROOM", 100)  # As with well over a hundred people in a real message.
    for person in range(3000, 3017):
        harness.writes(person, "hi")
    harness.settle()
    first = inbox(harness)
    assert len(first) == 8 + 2 and first[-2:] == ["1/3", "Next ›"]
    harness.tap("Next ›")
    second = names(harness)
    assert second[-3:] == ["‹ Back", "2/3", "Next ›"] and not {*first[:8]} & {*second[:8]}
    harness.claude.will_fail(Why.PLAN_LIMIT, times=9)
    harness.go(EVENING)
    [text] = digests(harness)
    left = int(text.split("and ")[-1].split()[0])
    assert left + text.count(", 7 h") == 17 and 0 < left < 17


def test_a_tap_on_a_name_brings_the_card_as_the_newest_message(harness: Harness) -> None:
    harness.telegram.packs["PACK"] = {
        "name": "PACK",
        "title": "x",
        "stickers": [{"file_id": "CAT", "file_unique_id": "cat", "type": "regular", "emoji": "🐱"}],
    }
    harness.push(
        "message",
        {**harness.message(1001, 1001), "sticker": {"set_name": "PACK", "emoji": "🐱", "file_id": "CAT"}},
    )
    harness.settle()
    harness.claude.will("yo", sticker="🐱")
    harness.writes(MIRA, "hi")
    harness.settle()
    harness.wait(5)
    harness.draft("hey", person=OWEN)
    old = harness.button("Say what to change")
    inbox(harness)
    harness.telegram.sounds.clear()
    harness.tap("Mira")
    assert harness.own_part().startswith("Draft for Mira") and harness.told[-2] == "STICKER CAT"
    assert len(harness.cards()) == 1 and harness.told.count("STICKER CAT") == 1 and not harness.telegram.sounds
    assert old[0] in harness.telegram.bot_chat  # The card of Owen stays where it is.
    harness.tap("Send")
    assert harness.got() == ["yo", "CAT"]
    harness.press(max(harness.telegram.bot_chat), f"card:{MIRA}")
    harness.settle()
    assert "There is no card" in harness.telegram.toasts[-1]


def test_the_digest_at_2100_names_who_waits_and_which_chats_have_new_memories(harness: Harness) -> None:
    three_wait(harness)
    memory = "Her cat is Biscuit (the person wrote it, 26 Dec 2026)"
    harness.agent.sdk.learns_with = lambda side: {"memory": memory if "locked out" in side.text else "", "gone": []}
    harness.go("2026-12-26 20:59")
    assert digests(harness) == []
    assert "agent_learned" in str(harness.log)
    asked = len(harness.claude.requests)
    harness.go(EVENING)
    [text] = digests(harness)
    assert text == "Today\n\nUrgent\nMira, 5 h\n\nNeeds a reply\nOwen, 7 h\n\nNew in my memory\nMira"
    assert len(harness.claude.requests) == asked
    harness.go("2026-12-26 22:00")
    harness.start()
    harness.go("2026-12-26 22:30")
    assert digests(harness) == [text] and len(harness.events("digest_told")) == 1
    harness.go("2026-12-27 21:00")
    assert len(digests(harness)) == 1 and "New in my memory" not in digests(harness)[0]  # The new one took its place.


def test_no_digest_comes_if_nobody_waits_and_nothing_is_new(harness: Harness) -> None:
    harness.draft("yo")
    harness.go(EVENING)
    assert len(digests(harness)) == 1
    harness.owner_writes(MIRA, "hey")
    harness.go("2026-12-27 21:00")
    assert digests(harness) == []


def test_a_digest_that_the_mac_slept_through_comes_on_the_same_evening_and_never_at_night(harness: Harness) -> None:
    harness.draft("yo", person=MIRA_TWO)
    harness.go("2026-12-27 01:00")
    assert digests(harness) == []
    harness.go("2026-12-27 23:10")
    assert len(digests(harness)) == 1
