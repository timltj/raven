"""Any message of the bot chat can be gone at any time: Telegram's auto-delete takes it, or the owner does, and nobody
tells the app. Each test here deletes first. Then the app edits, replaces or answers the message, and nothing fails.

A new kind of message needs a test here.
"""

import pytest

from raven.core.events import Why
from tests.raven.cards import card
from tests.raven.cards.test_inbox import EVENING, digests
from tests.raven.conversation.test_questions import answers, asked
from tests.raven.stickers.test_looks import gives
from tests.raven.stickers.test_news import named, news
from tests.raven.stickers.test_news import sends as sends_sticker
from tests.raven.world import MIRA, World


def all_goes(world: World) -> None:
    """Telegram deletes the whole bot chat, also what the owner typed."""
    for message in [*world.telegram.bot_chat, *world.telegram.typed]:
        world.telegram.owner_deletes(message)


def goes_on(world: World, seconds: int = 0) -> None:
    """As `World.wait`, but an error of Telegram fails the test."""
    world.now += seconds
    for _ in range(6):
        world.bot.step()


def taps_what_goes(world: World, label: str) -> None:
    """The owner taps a button, and its message is gone before the app gets the tap."""
    message, data = world.button(label)
    world.press(message, data)
    all_goes(world)
    goes_on(world)


def answers_what_goes(world: World, text: str) -> None:
    """The same for a reply to the newest message."""
    world.tell_bot(text, reply_to=max(world.telegram.bot_chat))
    all_goes(world)
    goes_on(world)


# --- a card ---


def test_a_new_draft_takes_the_place_of_one_that_is_gone(world: World) -> None:
    world.draft("ONE")
    all_goes(world)
    world.claude.will("TWO")
    world.writes(MIRA, "and?")
    goes_on(world)
    goes_on(world, 5)
    [shown] = world.cards()
    assert "TWO" in shown and len(world.told) == 1


def test_a_draft_that_is_gone_changes_when_it_can_go_no_more_and_comes_back_from_the_inbox(world: World) -> None:
    world.draft("ONE")
    all_goes(world)
    goes_on(world, 25 * 3600)
    assert world.events("send_changed") and world.cards() == []
    world.types("/inbox")
    world.tap("Mira")
    [shown] = world.cards()
    assert "ONE" in shown and "Send" not in world.labels()


def test_the_digest_names_the_person_of_a_draft_that_is_gone(world: World) -> None:
    world.draft("ONE")
    all_goes(world)
    world.at(EVENING)
    goes_on(world)
    assert digests(world) == ["Today\n\nNeeds a reply\nMira, 7 h"]


def test_a_tap_on_a_draft_that_goes_still_counts(world: World) -> None:
    world.draft("ONE")
    taps_what_goes(world, "Send")
    assert world.got() == ["ONE"]


@pytest.mark.parametrize("asks_first", [False, True])
def test_a_reply_to_a_card_that_goes_still_counts(world: World, asks_first: bool) -> None:
    if asks_first:
        world.claude.will_ask("Are you free on Friday?")
        world.writes(MIRA, "friday?")
        world.settle()
        world.wait(5)
    else:
        world.draft("ONE")
    world.agent.sdk.will([card(world, MIRA, "TWO"), "Done."])
    answers_what_goes(world, "yes, at 8")
    assert "TWO" in world.cards()[0] and world.agent.sdk.prompts[-1].endswith("\nyes, at 8")


# --- a page ---


@pytest.mark.parametrize("command", ["/start", "/help", "/inbox", "/memory", "/settings", "/status", "/stickers"])
def test_a_tap_on_a_page_that_goes_opens_the_next_page(world: World, command: str) -> None:
    world.draft("ONE")
    gives(world, named(world, "Cats"))
    world.types(command)
    page = world.telegram.bot_chat[max(world.telegram.bot_chat)]["markup"]["inline_keyboard"]
    for data in [button["callback_data"] for row in page for button in row if "callback_data" in button]:
        world.types("/help")  # So nothing of the page before is left.
        world.types(command)
        world.press(max(world.telegram.bot_chat), data)  # A label can be another one after a tap in the settings.
        all_goes(world)
        goes_on(world)
        assert len(world.told) == 1, data


def test_a_page_opens_after_the_one_before_it_is_gone(world: World) -> None:
    world.types("/help")
    all_goes(world)
    world.tell_bot("/status")
    goes_on(world)
    assert [text.split("\n")[0] for text in world.told] == ["All good"]


@pytest.mark.parametrize("taps", [(), ("Cats",), ("Cats", "Remove")])
def test_a_tap_on_a_page_of_the_stickers_that_goes_opens_the_next_page(world: World, taps: tuple[str, ...]) -> None:
    gives(world, named(world, "Cats"))
    world.types("/stickers")
    for label in taps:
        world.tap(label)
    page = world.telegram.bot_chat[max(world.telegram.bot_chat)]["markup"]["inline_keyboard"]
    taps_what_goes(world, page[0][0]["text"] if len(taps) != 1 else "Remove")
    assert len(world.told) == 1


def test_the_message_about_new_packs_is_gone_when_another_one_comes_and_when_one_is_removed(world: World) -> None:
    gives(world, named(world, "Cats"))
    all_goes(world)
    sends_sticker(world, named(world, "Dogs"))
    goes_on(world)
    assert "Cats" in news(world)[0] and "Dogs" in news(world)[0]
    world.types("/stickers")
    world.tap("Dogs")
    world.tap("Remove")
    taps_what_goes(world, "Remove")
    assert news(world) == []


# --- the conversation ---


def test_a_reply_to_an_answer_that_goes_still_counts(world: World) -> None:
    world.agent.sdk.will("ONE", "TWO")
    world.types("what is it?")
    answers_what_goes(world, "and then?")
    assert world.told == ["TWO"] and world.agent.sdk.prompts[-1].endswith("\nand then?")


def test_an_answer_comes_when_all_before_it_is_gone(world: World) -> None:
    world.agent.sdk.will("ONE")
    world.agent.hold()
    world.types("what is it?")
    all_goes(world)
    world.agent_goes_on()
    goes_on(world)
    assert world.told == ["ONE"] and world.telegram.live == ""
    assert {each["reply_to"] for each in world.telegram.bot_chat.values()} == {None}


def test_an_answer_to_a_question_that_goes_still_counts(world: World) -> None:
    asked(world)
    taps_what_goes(world, "From work")
    world.agent_goes_on()
    goes_on(world)
    assert answers(world) == [{"Which Ben?": "From work"}] and world.told[-1] == "Written."


# --- a notice ---


def test_the_next_digest_comes_when_the_last_one_is_gone(world: World) -> None:
    world.draft("ONE")
    world.go(EVENING)
    all_goes(world)
    world.at("2026-12-27 21:00")
    goes_on(world)
    assert len(digests(world)) == 1


def test_trouble_is_over_when_its_message_is_gone(world: World) -> None:
    world.claude.will_fail(Why.PLAN_LIMIT)
    world.writes(MIRA, "hi")
    world.settle()
    world.wait(5)
    all_goes(world)
    goes_on(world, 5 * 60)
    assert world.events("trouble_over") and len(world.told) == 1 and world.cards()


def test_the_message_about_the_connection_can_be_gone(world: World) -> None:
    all_goes(world)
    world.connect(enabled=False)
    goes_on(world)
    all_goes(world)
    world.connect(can_reply=True)
    goes_on(world)
    assert [text.split("\n")[0] for text in world.told] == ["Connected"]


def test_the_welcome_goes_on_when_its_step_is_gone(new: World) -> None:
    new.pair()
    all_goes(new)
    new.connect(can_reply=True)
    goes_on(new)
    assert len(new.told) == 1 and "Get your first draft" in new.told[0]
