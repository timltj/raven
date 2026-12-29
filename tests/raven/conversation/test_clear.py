"""`/clear`: the conversation starts anew, and the bot chat is as empty as it. No list says which messages there are, so these
tests look at what the owner still sees."""

from typing import Any

import pytest

from raven.conversation.conversation import FRESH
from raven.telegram.api import TelegramRejected
from tests.raven.cards.test_inbox import EVENING, digests
from tests.raven.world import MIRA, World

DAY = 24 * 3600


def seen(world: World) -> list[str]:
    """All that is on the screen of the owner."""
    return [*world.told, *world.telegram.typed.values()]


def cleared(world: World) -> list[list[int]]:
    return [params["message_ids"] for method, params in world.telegram.calls if method == "deleteMessages"]


def test_all_of_the_chat_goes_whoever_wrote_it(world: World) -> None:
    world.types("one")
    world.types("/settings")
    world.go(EVENING)
    world.types("two")
    assert len(seen(world)) > 4
    world.types("/clear")
    assert seen(world) == [FRESH]


def test_a_draft_goes_from_the_screen_and_comes_back_from_the_inbox(world: World) -> None:
    world.draft("sure, 7")
    world.types("/clear")
    assert seen(world) == [f"{FRESH} 1 chat still waits: /inbox"]
    world.wait(60)
    assert world.cards() == []
    world.types("/inbox")
    world.tap("Mira")
    world.tap("Send")
    assert world.got() == ["sure, 7"]


def test_the_new_conversation_hears_that_the_draft_is_there(world: World) -> None:
    world.draft("sure, 7")
    world.types("/clear")
    world.types("hi")
    assert f"The owner has a card for chat {MIRA}: a draft." in world.agent.sdk.prompts[-1]


def test_what_comes_after_it_stays(world: World) -> None:
    for text in ("one", "/clear", "two"):
        world.tell_bot(text)
    world.settle()
    assert [*world.telegram.typed.values()] == ["two"] and world.told[0] == FRESH and len(world.told) == 2


def test_an_answer_that_it_ends_does_not_come_into_the_empty_chat(world: World) -> None:
    world.agent.hold()
    world.types("one")
    world.types("/clear")
    world.agent_goes_on()
    world.wait(1)
    assert seen(world) == [FRESH]


def test_the_chat_stays_as_long_as_the_conversation_does(world: World) -> None:
    """What the owner sees is what Claude knows, also while the agent is away."""
    world.types("one")
    world.agent_stops()
    world.types("/clear")
    assert "answer 1" in world.told
    world.agent.start()
    for _ in range(3):
        world.wait(10)
    assert seen(world) == [FRESH]


def test_a_page_and_the_digest_come_anew_after_it(world: World) -> None:
    world.draft()
    world.types("/help")
    world.types("/clear")
    world.types("/help")
    assert len(world.told) == 2 and world.bot.parts.app.now.to_delete == []
    world.go(EVENING)
    assert digests(world)


def test_a_message_that_telegram_does_not_delete_any_more_stays_and_all_newer_ones_go(world: World) -> None:
    for number in range(70):
        world.telegram.sent_at[world.telegram.next_id()] = world.now - number
    old = world.types("OLD")
    world.wait(2 * DAY)
    world.types("new")
    world.types("/clear")
    assert max(world.telegram.typed) == old and "new" not in world.telegram.typed.values()
    assert world.told[-1] == FRESH and "answer 2" not in world.told
    assert world.bot.parts.app.now.clearing is None and len(cleared(world)) < 20


def test_the_next_one_only_looks_at_what_is_new(world: World) -> None:
    world.types("/clear")
    before = len(cleared(world))
    world.types("one")
    world.types("/clear")
    [last] = cleared(world)[before:]
    assert len(last) < 10 and seen(world) == [FRESH]


@pytest.mark.parametrize("restarts", [False, True])
def test_it_goes_on_after_too_many_calls_and_after_a_stop(world: World, restarts: bool) -> None:
    world.types("one")
    world.telegram.fail["deleteMessages"] = TelegramRejected(429)
    world.types("/clear")
    assert "answer 1" in world.told
    del world.telegram.fail["deleteMessages"]
    if restarts:
        world.start()
    world.wait(1)
    assert seen(world) == [FRESH]


def test_each_call_has_as_many_as_telegram_takes(world: World) -> None:
    world.types("/clear")
    calls: Any = cleared(world)
    assert all(0 < len(each) <= 100 for each in calls) and calls[0][-1] > calls[-1][0] == 1
