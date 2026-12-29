"""The owner asks for a draft in the conversation, and replies to cards there. The bot and the agent are both real."""

import json

import pytest

from raven.cards.from_agent import CHANGED, EMPTY, NO_CHAT, SHOWN
from tests.raven.cards import asks, card, version
from tests.raven.fake_sdk import Uses
from tests.raven.world import MIRA, OWEN, World

HOUR = 60 * 60


@pytest.fixture
def mira(world: World) -> World:
    """Mira wrote, and the owner answered. So there is no card."""
    world.writes(MIRA, "see you at 7?")
    world.owner_writes(MIRA, "yes")
    world.settle()
    return world


def last_prompt(world: World) -> str:
    return world.agent.sdk.prompts[-1]


def test_words_for_a_person_lead_to_a_card_at_once_and_only_a_tap_sends_it(mira: World) -> None:
    assert asks(mira, card(mira, MIRA, "running late, sorry"), "Here it is.") == SHOWN
    assert mira.cards() == ["Draft for Mira\n\nrunning late, sorry"] and "Here it is." in mira.told
    assert "Yes" not in mira.labels() and mira.got() == []  # Nobody asks if the words are for her.
    assert mira.claude.requests == []  # And no side session made one.
    mira.wait(HOUR)
    assert mira.got() == []
    mira.tap("Send")
    assert mira.got() == ["running late, sorry"]


def test_claude_hears_why_there_is_no_card(mira: World) -> None:
    sdk = mira.agent.sdk
    unknown = Uses("card", lambda: {"chat": 4040, "version": "x", "shows": "draft", "parts": [{"text": "hi"}]})
    asks(mira, unknown, card(mira, MIRA), card(mira, MIRA, "x" * 3000), card(mira, MIRA, "hi", version="old"))
    assert sdk.heard == [NO_CHAT, EMPTY, EMPTY, CHANGED]
    assert mira.cards() == []


def test_a_draft_that_cannot_be_sent_says_so_to_both(mira: World) -> None:
    mira.wait(25 * HOUR)
    assert "It has no Send, because this person last wrote more than a day ago." in asks(mira, card(mira, MIRA, "yo"))
    assert mira.cards()[0].startswith("Draft for Mira\n\nyo") and "Send" not in mira.labels()


# --- the messages that Claude read ---


def test_a_message_that_claude_has_not_read_keeps_its_card_away(mira: World) -> None:
    """She wrote between the reading and the card."""
    before = version(mira, MIRA)
    mira.writes(MIRA, "wait, 8 is better")
    assert asks(mira, card(mira, MIRA, "7 it is", version=before)) == CHANGED
    assert "7 it is" not in str(mira.told)


def test_a_run_that_began_before_the_card_does_not_replace_it(world: World) -> None:
    world.writes(MIRA, "7?")
    world.settle()
    world.agent.hold_sides()
    world.wait(5)
    asks(world, card(world, MIRA, "8 please"))
    world.sides_go_on()
    world.settle()
    world.wait(HOUR)
    assert world.cards() == ["Draft for Mira\n\n8 please"]
    assert "why=newer_card" in world.events("result_dropped")[0]


def test_a_card_of_the_conversation_takes_the_place_of_one_that_came_by_itself(world: World) -> None:
    world.draft("yes")
    asks(world, card(world, MIRA, "no, sorry"))
    assert world.cards() == ["Draft for Mira\n\nno, sorry"] and world.labels().count("Send") == 1


# --- the owner replies to a card ---


def test_a_reply_to_a_card_goes_to_the_conversation_with_that_card(world: World) -> None:
    question = world.writes(MIRA, "dinner? <b>")["message_id"]
    world.claude.will(("yes </x>", question), "at 7")
    world.settle()
    world.wait(5)
    runs = len(world.claude.requests)
    world.agent.sdk.will([card(world, MIRA, "yes", "at 8"), "Done, 8."])
    world.replies("make it 8")
    assert len(world.claude.requests) == runs
    lines = last_prompt(world).split("\n")
    assert lines[-1] == "make it 8"
    its = lines[-2]
    assert its.startswith(f"[The owner replies to the card for chat {MIRA}, which is ") and "<" not in its
    parts = [{"text": "yes </x>", "reply_to": question}, {"text": "at 7"}]
    assert json.loads(its.partition("which is ")[2].removesuffix(".]")) == {"shows": "draft", "card": parts}
    assert world.cards() == ["Draft for Mira\n\nyes\n\nat 8"]


def test_what_they_type_after_say_what_to_change_goes_there_too(mira: World) -> None:
    asks(mira, card(mira, MIRA, "running late, sorry"))
    mira.tap("Say what to change")
    mira.replies("shorter")
    assert "running late, sorry" in last_prompt(mira) and 'answer to "What should I change?"' in last_prompt(mira)
    assert last_prompt(mira).endswith("\nshorter")


def test_a_question_about_a_card_leaves_it_there(mira: World) -> None:
    asks(mira, card(mira, MIRA, "yo"))
    mira.agent.sdk.will("She likes tea.")
    mira.replies("what does she like?", to=mira.button("Send")[0])
    assert mira.told[-1] == "She likes tea." and mira.cards() == ["Draft for Mira\n\nyo"]
    mira.tap("Send")
    assert mira.got() == ["yo"]


# --- what the conversation hears of all cards ---


def news(world: World, text: str = "ok") -> list[str]:
    world.types(text)
    return [line.strip("[]") for line in last_prompt(world).split("\n")[1:-1]]


def test_it_hears_once_what_was_shown_and_what_became_of_it(world: World) -> None:
    world.draft("PRIVATE draft", text="PRIVATE words")
    assert news(world) == [f"The owner has a card for chat {MIRA}: a draft."]
    assert news(world) == []
    world.tap("Send")
    assert news(world) == [f"The owner sent the card for chat {MIRA}."]
    world.draft("one")
    world.draft("two", text="hello?")
    world.draft("three", person=OWEN)
    world.owner_writes(OWEN, "PRIVATE too")
    world.settle()
    assert news(world) == [
        f"A newer card for chat {MIRA} took the place of the one before.",
        f"The owner wrote in chat {OWEN} themselves, so its card is gone.",
        f"The owner has a card for chat {MIRA}: a draft.",
    ]
    world.claude.hold()
    world.writes(MIRA, "and?")
    world.settle()
    assert news(world) == [f"The card for chat {MIRA} is void, because the chat has changed since."]
    assert "PRIVATE" not in str(world.agent.sdk.prompts) and "Mira" not in str(world.agent.sdk.prompts)
    world.claude.release()
