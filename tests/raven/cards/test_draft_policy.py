"""When Claude looks at a chat for a card."""

import pytest

from raven.cards.draft_policy import has_to_look, has_to_look_at_start, starts_at, why_dropped
from raven.chats.state import Card, ChatState, Edited, Message
from raven.core.events import By, Dropped, Shows

DAY = 24 * 60 * 60
NOW = 100 * DAY
LONG_AGO = 10 * DAY  # The first start of the app.
PERSON = Message(id=1, at=NOW - 60, by=By.PERSON, text="hi")
OWNER = Message(id=2, at=NOW - 30, by=By.OWNER, text="hey")
CARD = Card(shows=Shows.DRAFT, version="before", run="abc123")


def chat(**fields: object) -> ChatState:
    return ChatState(name="Mira").with_new(**fields)


def test_it_starts_when_the_chat_is_due_and_the_memory_is_right() -> None:
    assert starts_at(chat()) is None
    assert starts_at(chat(due_at=NOW)) == NOW
    assert starts_at(chat(due_at=NOW, fix=[Edited(id=1, at=NOW)])) is None


@pytest.mark.parametrize(
    ("messages", "card", "looks"),
    [
        ([PERSON], None, True),
        ([PERSON, OWNER], None, False),  # The owner has answered.
        ([PERSON, OWNER], CARD, True),  # The card is about an older chat, such as after an edit.
        ([], None, False),
    ],
)
def test_claude_looks_if_the_person_waits_or_a_card_is_there(
    messages: list[Message], card: Card | None, looks: bool
) -> None:
    assert has_to_look(chat(due_at=NOW, card=card), messages, "now", LONG_AGO) is looks


def test_claude_looks_at_the_same_messages_only_once() -> None:
    assert has_to_look(chat(judged="before"), [PERSON], "now", LONG_AGO)
    assert not has_to_look(chat(judged="now"), [PERSON], "now", LONG_AGO)


def test_a_chat_that_waited_for_over_a_day_at_the_first_start_is_left_out() -> None:
    a_day_later = PERSON.at + DAY
    assert has_to_look(chat(), [PERSON], "now", a_day_later)
    assert not has_to_look(chat(), [PERSON], "now", a_day_later + 1)
    assert has_to_look(chat(card=CARD), [PERSON], "now", a_day_later + 1)  # The owner asked for one.


def test_at_a_start_claude_looks_at_who_waits_for_less_than_a_week() -> None:
    week_later = PERSON.at + 7 * DAY
    assert has_to_look_at_start(chat(), [PERSON], "now", week_later - 1, LONG_AGO)
    assert not has_to_look_at_start(chat(), [PERSON], "now", week_later, LONG_AGO)


def test_at_a_start_claude_does_not_look_again_at_what_is_right_or_due_already() -> None:
    assert not has_to_look_at_start(chat(judged="now"), [PERSON], "now", NOW, LONG_AGO)
    assert not has_to_look_at_start(chat(due_at=NOW + 3), [PERSON], "now", NOW, LONG_AGO)
    assert not has_to_look_at_start(chat(card=CARD), [PERSON, OWNER], "now", NOW, LONG_AGO)
    assert not has_to_look_at_start(chat(), [PERSON], "now", NOW, first_start_at=NOW + DAY)
    assert not has_to_look_at_start(chat(), [], "now", NOW, LONG_AGO)


def test_an_answer_counts_only_for_the_messages_that_claude_read_and_says_why_if_not() -> None:
    assert why_dropped("now", "now") is None
    assert why_dropped("before", "now") is Dropped.CHAT_CHANGED
    assert why_dropped("now", None) is Dropped.CHAT_GONE


def test_an_answer_does_not_replace_a_newer_card_of_the_conversation() -> None:
    assert why_dropped("now", "now", has_newer_card=True) is Dropped.NEWER_CARD
    assert why_dropped("before", "now", has_newer_card=True) is Dropped.CHAT_CHANGED
    assert why_dropped("now", None, has_newer_card=True) is Dropped.CHAT_GONE
