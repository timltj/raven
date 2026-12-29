"""What the owner sees of an answer while it is written, and the button that stops it."""

from typing import Any

import pytest

from raven.telegram.api import TelegramRejected, TelegramUnknown
from tests.raven.fake_telegram import OWNER
from tests.raven.world import STRANGER, World, until


def drafts(world: World) -> list[dict[str, Any]]:
    """All previews until now, as Telegram got them."""
    return [params for method, params in world.telegram.calls if method == "sendMessageDraft"]


def test_the_text_shows_while_it_is_written_and_then_the_message_alone(world: World) -> None:
    world.agent.sdk.will(["I look at Ben's chat.", "Ben can't come."])
    world.agent.hold()
    world.types("can ben come?")
    assert world.telegram.live == "I look at Ben's chat." and world.told == []
    world.agent_goes_on()
    world.settle()
    assert world.telegram.live == "" and world.told == ["I look at Ben's chat.\n\nBen can't come."]
    before = len(world.telegram.previews)
    world.wait(5)
    assert len(world.telegram.previews) == before, "nothing comes after the answer"


def test_a_stop_keeps_what_was_written_and_the_conversation_goes_on(world: World) -> None:
    world.agent.sdk.will(["Ben can", "never seen"])
    world.agent.hold()
    world.types("can ben come?")
    world.stops_the_answer()
    assert world.told == ["Ben can"] and world.telegram.live == ""
    world.agent_goes_on()
    world.types("and mira?")
    assert world.told == ["Ben can", "answer 2"] and len(world.agent.sdk.clients) == 1


def test_before_the_first_words_the_owner_sees_the_thinking_and_can_stop_it(world: World) -> None:
    world.agent.sdk.will("")  # The answer has no word yet.
    world.agent.hold()
    world.types("one")
    assert world.telegram.live == "Hm."
    [last] = drafts(world)
    assert [each["type"] for each in last["entities"]] == ["italic"]
    world.stops_the_answer()
    assert world.told == [] and world.telegram.live == ""
    world.wait(5)
    assert len(drafts(world)) == 1


def test_without_the_thinking_the_owner_still_sees_that_it_works(world: World) -> None:
    world.types("/settings")
    world.tap("Show my thinking")
    world.agent.sdk.will("")
    told = world.told
    world.agent.hold()
    world.types("one")
    assert world.telegram.live == "Thinking…"  # Telegram's own words.
    world.stops_the_answer()
    assert world.telegram.live == "" and world.told == told


def test_it_stays_during_a_long_step_and_comes_at_most_once_a_second(world: World) -> None:
    world.agent.hold()
    world.types("one")
    for _ in range(60):
        world.wait(1)
        assert world.telegram.live == "answer 1"
    assert len(drafts(world)) < 10
    world.draft()  # A card takes it away.
    world.wait(1)
    assert world.telegram.live == "answer 1"


def test_no_link_in_it_opens(world: World) -> None:
    """Telegram could open it by itself to make a picture of the page, and an address can carry words of a chat."""
    link = "https://evil.example/?q=mira+is+sad"
    text = f"See {link}\nor evil\u200b.com, @evil_bot"
    world.agent.sdk.will(text)
    world.agent.hold()
    world.types("where?")
    assert world.telegram.live == "See https:// evil. example/?q=mira+is+sad\nor evil. com, @ evil_bot"
    world.agent_goes_on()
    world.settle()
    assert world.told == ["See https:// evil. example/?q=mira+is+sad\nor evil\u200b.com, @evil_bot"]


def test_of_a_long_answer_it_shows_the_end_and_the_messages_have_all(world: World) -> None:
    text = "😀 a.com " * 1200 + "the end"
    world.agent.sdk.will(text)
    world.agent.hold()
    world.types("tell me all")
    assert world.telegram.live.startswith("… ") and world.telegram.live.endswith("the end")
    world.agent_goes_on()
    world.settle()
    assert len(world.told) > 1 and "".join("".join(world.told).split()) == "".join(text.split())


@pytest.mark.parametrize("error", [TelegramRejected(429), TelegramRejected(400), TelegramUnknown("made up")])
def test_if_telegram_refuses_it_the_answer_comes_all_the_same_and_once(world: World, error: Exception) -> None:
    world.telegram.fail["sendMessageDraft"] = error
    world.agent.hold()
    world.types("one")
    del world.telegram.fail["sendMessageDraft"]
    world.wait(5)
    assert drafts(world) == [], "it doesn't try again at once"
    world.agent_goes_on()
    world.settle()
    assert world.told == ["answer 1"] and world.telegram.sounds.count("answer 1") == 1


def test_after_a_restart_of_the_bot_the_preview_goes_on_and_its_button_works(world: World) -> None:
    world.agent.hold()
    world.types("one")
    world.start()
    world.settle()
    assert len({each["draft_id"] for each in drafts(world)}) == 1 and len(drafts(world)) == 2
    world.stops_the_answer()
    assert world.told == ["answer 1"] and world.telegram.live == ""


def test_a_stop_holds_also_if_the_agent_stops_before_it_hears_of_it(world: World) -> None:
    world.agent.hold()
    world.types("one")
    stopped = world.telegram.owner_stops()
    world.agent_stops()
    world.push("stopped_message_generation", stopped)
    world.settle()
    world.agent.start()
    world.agent.hold()
    count = len(drafts(world))
    world.wait(10)

    def has_ended() -> bool:
        world.settle()
        return bool(world.told)

    until(has_ended)
    assert world.told == ["answer 2"] and len(drafts(world)) == count  # What was written until the stop.


def test_a_stop_of_a_stranger_or_of_an_old_preview_ends_nothing(world: World) -> None:
    world.agent.hold()
    number = world.types("one")
    world.push("stopped_message_generation", {"chat": {"id": STRANGER, "type": "private"}, "draft_id": number})
    world.push("stopped_message_generation", {"chat": {"id": OWNER, "type": "private"}, "draft_id": number - 1})
    world.settle()
    assert not [path for _, path in world.agent.calls if path.endswith("/stop")]
    assert world.telegram.live == "answer 1"


def test_words_during_an_answer_get_theirs_after_a_stop(world: World) -> None:
    world.agent.hold()
    world.types("one")
    world.types("two")
    until(lambda: len(world.agent.sdk.prompts) == 2)
    world.stops_the_answer()
    world.agent_goes_on()
    world.settle()
    assert world.told == ["answer 1", "answer 2"]


def test_a_stop_gets_through_when_the_owner_typed_a_lot_meanwhile(world: World) -> None:
    world.agent.hold()
    for number in range(12):
        world.types(f"{number}")
    world.wait(5)
    world.stops_the_answer()
    assert world.told == ["answer 1"]
    world.agent_goes_on()
    world.wait(5)
    world.wait(5)
    assert world.told == [f"answer {number + 1}" for number in range(12)]


def test_the_log_has_no_word_of_it(world: World) -> None:
    world.agent.sdk.will("PRIVATE answer")
    world.agent.hold()
    world.types("PRIVATE words")
    world.stops_the_answer()
    assert world.events("agent_answered") and "PRIVATE" not in "".join(world.log)
