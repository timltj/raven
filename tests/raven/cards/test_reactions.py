"""A card can suggest a reaction. Telegram has no way for a bot to add one for the owner, so they do it themselves."""

from typing import Any

import pytest

from tests.raven.harness import MIRA, OWEN, Harness

LINE = 'React with ❤ to "dimsum for dinner". I can\'t do that for you, so add it in the chat yourself.'


def hears(harness: Harness, *bubbles: Any, reaction: str = "❤", **fields: Any) -> int:
    """She writes about dinner, and Claude answers with a reaction to that. Returns the number of her message."""
    number: int = harness.writes(MIRA, "dimsum for dinner")["message_id"]
    harness.claude.will(*bubbles, **{"reaction": reaction, "react_to": number, **fields})
    harness.settle()
    harness.wait(5)
    return number


def test_a_draft_can_have_a_reaction_beside_it_and_send_only_sends_the_draft(harness: Harness) -> None:
    hears(harness, "enjoy!")
    assert harness.cards() == [f"Draft for Mira\n\nenjoy!\n\n{LINE}"]
    harness.tap("Send")
    assert harness.got() == ["enjoy!"] and harness.cards() == []
    assert harness.telegram.toasts == ["Sent. Now add the ❤ yourself."]
    assert not [method for method, _ in harness.telegram.calls if method == "setMessageReaction"]


def test_a_reaction_alone_is_a_card_without_send(harness: Harness) -> None:
    hears(harness)
    assert harness.told[-1].startswith("New from Mira\ndimsum for dinner\n\nReaction for Mira\n" + LINE)
    assert harness.labels() == ["Dismiss"] and ("bold", "Reaction for Mira") in harness.looks()
    harness.press(max(harness.telegram.bot_chat), f"send:{MIRA}")
    harness.settle()
    assert harness.telegram.people == {} and "This card is old" in harness.telegram.toasts[0]


def test_nobody_waits_because_of_a_reaction(harness: Harness) -> None:
    """The app can't see if the owner added it. So the chat isn't in the inbox and the digest until that person writes."""
    hears(harness)
    harness.types("/inbox")
    assert harness.told[-1].startswith("Nobody's waiting")
    harness.go("2026-12-26 21:30")
    assert not any(text.startswith("Today") for text in harness.told)


# --- what Claude gives is checked ---


def test_the_same_emoji_can_come_in_two_forms(harness: Harness) -> None:
    hears(harness, reaction=" ❤\ufe0f ")
    assert LINE in harness.cards()[0]


@pytest.mark.parametrize("emoji", ["🦖", "Tap here: https://ferry.au"])
def test_what_telegram_has_no_reaction_for_is_left_out(harness: Harness, emoji: str) -> None:
    hears(harness, "enjoy!", reaction=emoji)
    assert harness.cards() == ["Draft for Mira\n\nenjoy!"]


def test_a_reaction_is_only_for_a_message_of_that_person(harness: Harness) -> None:
    other = harness.writes(OWEN, "hi")["message_id"]
    own = harness.owner_writes(MIRA, "hey")["message_id"]
    harness.settle()
    harness.wait(5)
    for number in (other, own, 0, -1):
        hears(harness, "enjoy!", react_to=number)
        assert harness.cards() == ["Draft for Mira\n\nenjoy!"]
