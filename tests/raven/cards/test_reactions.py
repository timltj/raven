"""A card can suggest a reaction. Telegram has no way for a bot to add one for the owner, so they do it themselves."""

from typing import Any

import pytest

from tests.raven.world import MIRA, OWEN, World

LINE = 'React with ❤ to "dimsum for dinner". I can\'t do that for you, so add it in the chat yourself.'


def hears(world: World, *bubbles: Any, reaction: str = "❤", **fields: Any) -> int:
    """She writes about dinner, and Claude answers with a reaction to that. Returns the number of her message."""
    number: int = world.writes(MIRA, "dimsum for dinner")["message_id"]
    world.claude.will(*bubbles, **{"reaction": reaction, "react_to": number, **fields})
    world.settle()
    world.wait(5)
    return number


def test_a_draft_can_have_a_reaction_beside_it_and_send_only_sends_the_draft(world: World) -> None:
    hears(world, "enjoy!")
    assert world.cards() == [f"Draft for Mira\n\nenjoy!\n\n{LINE}"]
    world.tap("Send")
    assert world.got() == ["enjoy!"] and world.cards() == []
    assert world.telegram.toasts == ["Sent. Now add the ❤ yourself."]
    assert not [method for method, _ in world.telegram.calls if method == "setMessageReaction"]


def test_a_reaction_alone_is_a_card_without_send(world: World) -> None:
    hears(world)
    assert world.told[-1].startswith("New from Mira\ndimsum for dinner\n\nReaction for Mira\n" + LINE)
    assert world.labels() == ["Dismiss"] and ("bold", "Reaction for Mira") in world.looks()
    world.press(max(world.telegram.bot_chat), f"send:{MIRA}")
    world.settle()
    assert world.telegram.people == {} and "This card is old" in world.telegram.toasts[0]


def test_nobody_waits_because_of_a_reaction(world: World) -> None:
    """The app can't see if the owner added it. So the chat isn't in the inbox and the digest until that person writes."""
    hears(world)
    world.types("/inbox")
    assert world.told[-1].startswith("Nobody's waiting")
    world.go("2026-12-26 21:30")
    assert not any(text.startswith("Today") for text in world.told)


# --- what Claude gives is checked ---


def test_the_same_emoji_can_come_in_two_forms(world: World) -> None:
    hears(world, reaction=" ❤\ufe0f ")
    assert LINE in world.cards()[0]


@pytest.mark.parametrize("emoji", ["🦖", "Tap here: https://ferry.au"])
def test_what_telegram_has_no_reaction_for_is_left_out(world: World, emoji: str) -> None:
    hears(world, "enjoy!", reaction=emoji)
    assert world.cards() == ["Draft for Mira\n\nenjoy!"]


def test_a_reaction_is_only_for_a_message_of_that_person(world: World) -> None:
    other = world.writes(OWEN, "hi")["message_id"]
    own = world.owner_writes(MIRA, "hey")["message_id"]
    world.settle()
    world.wait(5)
    for number in (other, own, 0, -1):
        hears(world, "enjoy!", react_to=number)
        assert world.cards() == ["Draft for Mira\n\nenjoy!"]
