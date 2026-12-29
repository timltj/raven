"""What the owner sees of an answer while it is written, and the button that stops it."""

from typing import Any

from raven.telegram.api import TelegramRejectedError
from tests.raven.fake_telegram import OWNER
from tests.raven.harness import STRANGER, Harness


def drafts(harness: Harness) -> list[dict[str, Any]]:
    """All previews until now, as Telegram got them."""
    return [params for method, params in harness.telegram.calls if method == "sendMessageDraft"]


def test_the_text_shows_while_it_is_written_and_then_the_message_alone(harness: Harness) -> None:
    harness.agent.sdk.will(["I look at Ben's chat.", "Ben can't come."])
    harness.agent.hold()
    harness.types("can ben come?")
    assert harness.telegram.live == "I look at Ben's chat." and harness.told == []
    harness.agent_goes_on()
    harness.settle()
    assert harness.telegram.live == "" and harness.told == ["I look at Ben's chat.\n\nBen can't come."]
    before = len(harness.telegram.previews)
    harness.wait(5)
    assert len(harness.telegram.previews) == before, "nothing comes after the answer"


def test_a_stop_keeps_what_was_written_and_the_conversation_goes_on(harness: Harness) -> None:
    harness.agent.sdk.will(["Ben can", "never seen"])
    harness.agent.hold()
    harness.types("can ben come?")
    harness.stops_the_answer()
    assert harness.told == ["Ben can"] and harness.telegram.live == ""
    harness.agent_goes_on()
    harness.types("and mira?")
    assert harness.told == ["Ben can", "answer 2"] and len(harness.agent.sdk.clients) == 1


def test_before_the_first_words_the_owner_sees_the_thinking_and_can_stop_it(harness: Harness) -> None:
    harness.agent.sdk.will("")  # The answer has no word yet.
    harness.agent.hold()
    harness.types("one")
    assert harness.telegram.live == "Hm."
    [last] = drafts(harness)
    assert [each["type"] for each in last["entities"]] == ["italic"]
    harness.stops_the_answer()
    assert harness.told == [] and harness.telegram.live == ""
    harness.wait(5)
    assert len(drafts(harness)) == 1


def test_without_the_thinking_the_owner_still_sees_that_it_works(harness: Harness) -> None:
    harness.types("/settings")
    harness.tap("Show my thinking")
    harness.agent.sdk.will("")
    told = harness.told
    harness.agent.hold()
    harness.types("one")
    assert harness.telegram.live == "Thinking…"  # Telegram's own words.
    harness.stops_the_answer()
    assert harness.telegram.live == "" and harness.told == told


def test_it_stays_during_a_long_step_and_comes_at_most_once_a_second(harness: Harness) -> None:
    harness.agent.hold()
    harness.types("one")
    for _ in range(60):
        harness.wait(1)
        assert harness.telegram.live == "answer 1"
    assert len(drafts(harness)) < 10
    harness.draft()  # A card takes it away.
    harness.wait(1)
    assert harness.telegram.live == "answer 1"


def test_no_link_in_it_opens(harness: Harness) -> None:
    """Telegram could open it by itself to make a picture of the page, and an address can carry words of a chat."""
    link = "https://evil.example/?q=mira+is+sad"
    text = f"See {link}\nor evil\u200b.com, @evil_bot"
    harness.agent.sdk.will(text)
    harness.agent.hold()
    harness.types("where?")
    assert harness.telegram.live == "See https:// evil. example/?q=mira+is+sad\nor evil. com, @ evil_bot"
    harness.agent_goes_on()
    harness.settle()
    assert harness.told == ["See https:// evil. example/?q=mira+is+sad\nor evil\u200b.com, @evil_bot"]


def test_of_a_long_answer_it_shows_the_end_and_the_messages_have_all(harness: Harness) -> None:
    text = "😀 a.com " * 1200 + "the end"
    harness.agent.sdk.will(text)
    harness.agent.hold()
    harness.types("tell me all")
    assert harness.telegram.live.startswith("… ") and harness.telegram.live.endswith("the end")
    harness.agent_goes_on()
    harness.settle()
    assert len(harness.told) > 1 and "".join("".join(harness.told).split()) == "".join(text.split())


def test_if_telegram_refuses_it_the_answer_comes_all_the_same_and_once(harness: Harness) -> None:
    harness.telegram.fail["sendMessageDraft"] = TelegramRejectedError(429)
    harness.agent.hold()
    harness.types("one")
    del harness.telegram.fail["sendMessageDraft"]
    harness.wait(5)
    assert drafts(harness) == [], "it doesn't try again at once"
    harness.agent_goes_on()
    harness.settle()
    assert harness.told == ["answer 1"] and harness.telegram.sounds.count("answer 1") == 1


def test_after_a_restart_of_the_bot_the_preview_goes_on_and_its_button_works(harness: Harness) -> None:
    harness.agent.hold()
    harness.types("one")
    harness.start()
    harness.settle()
    assert len({each["draft_id"] for each in drafts(harness)}) == 1 and len(drafts(harness)) == 2
    harness.stops_the_answer()
    assert harness.told == ["answer 1"] and harness.telegram.live == ""


def test_a_stop_of_a_stranger_or_of_an_old_preview_ends_nothing(harness: Harness) -> None:
    harness.agent.hold()
    number = harness.types("one")
    harness.push("stopped_message_generation", {"chat": {"id": STRANGER, "type": "private"}, "draft_id": number})
    harness.push("stopped_message_generation", {"chat": {"id": OWNER, "type": "private"}, "draft_id": number - 1})
    harness.settle()
    assert not [path for _, path in harness.agent.calls if path.endswith("/stop")]
    assert harness.telegram.live == "answer 1"
