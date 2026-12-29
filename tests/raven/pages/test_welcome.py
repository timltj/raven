"""A new owner gets from the empty chat to their first draft: one welcome with three steps, until a draft is there."""

from typing import Any

import pytest

from raven.telegram.api import TelegramUnknownError
from tests.raven.fake_telegram import OWNER
from tests.raven.harness import MIRA, OWEN, STRANGER, Harness

STEPS = ["1. Pair your account", "2. Connect me to your chats", "3. Get your first draft"]
EXPLAINS = "Send: the draft above goes out, exactly as it is."


def welcomes(harness: Harness) -> list[int]:
    return [number for number, each in harness.telegram.bot_chat.items() if "1. Pair your account" in each["text"]]


def open_step(harness: Harness) -> str:
    """The bold step of the one welcome that is there. The ones before it are struck through."""
    [number] = welcomes(harness)
    return step_in(harness, number)


def step_in(harness: Harness, number: int) -> str:
    looks = harness.looks(number)
    assert looks[0] == ("bold", "Hi Theo, I'm Raven.")
    [step] = [part for look, part in looks[1:] if look == "bold"]
    assert [part for look, part in looks if look == "strikethrough"] == STEPS[: STEPS.index(step)]
    assert all(each in harness.telegram.bot_chat[number]["text"].split("\n") for each in STEPS)
    return step


def connects(harness: Harness, can_reply: bool = False) -> None:
    harness.connect(can_reply=can_reply)
    harness.settle()


# --- the steps ---


def test_the_welcome_leads_to_the_first_draft_and_goes_with_it(new: Harness) -> None:
    new.pair()
    assert open_step(new) == STEPS[1] and "open Settings, then Chat Automation" in new.told[-1]
    new.start()
    connects(new, can_reply=True)
    assert open_step(new) == STEPS[2] and "Try it now" in new.told[-1] and "Chat Automation" not in new.told[-1]
    new.start()
    new.settle()
    assert len(new.told) == 1
    new.draft("yo")
    assert len(new.told) == 1 and EXPLAINS in new.told[0]


def test_without_the_right_to_reply_step_2_stays_open_and_says_so(new: Harness) -> None:
    new.pair()
    connects(new)
    assert open_step(new) == STEPS[1] and "I can't reply for you yet" in new.told[-1]
    connects(new, can_reply=True)
    assert open_step(new) == STEPS[2]


def test_a_new_owner_who_disconnects_is_back_at_step_2(new: Harness) -> None:
    new.pair()
    connects(new, can_reply=True)
    new.connect(enabled=False)
    new.settle()
    assert open_step(new) == STEPS[1] and len(new.told) == 1


def test_a_draft_that_cant_go_ends_the_welcome_only_when_it_can(new: Harness) -> None:
    new.pair()
    connects(new)
    new.draft("yo")
    assert open_step(new) == STEPS[1] and "Send" not in new.labels() and EXPLAINS not in new.cards()[0]
    connects(new, can_reply=True)
    assert welcomes(new) == [] and "Send" in new.labels() and EXPLAINS in new.cards()[0]


def test_start_brings_the_welcome_again(new: Harness) -> None:
    new.pair()
    before = welcomes(new)
    new.types("/start")
    assert open_step(new) == STEPS[1] and welcomes(new) != before and new.telegram.typed.keys() == {min(before) - 1}


# --- the first card ---


def test_only_the_first_draft_explains_its_buttons(new: Harness) -> None:
    new.pair()
    connects(new, can_reply=True)
    for person in (MIRA, OWEN):
        new.claude.will("yo")
        new.writes(person, "hi")
    new.settle()
    new.wait(5)
    assert len(new.told) == 2 and [EXPLAINS in text for text in new.told].count(True) == 1
    new.draft("yes", text="and now?")
    new.draft("no", person=OWEN, text="and now?")
    assert len(new.told) == 2 and not any(EXPLAINS in text for text in new.told)


def test_the_first_draft_explains_each_button_that_it_has_and_sends_only_the_draft(new: Harness) -> None:
    new.pair()
    connects(new, can_reply=True)
    new.claude.will("yo")
    new.writes(MIRA, "hi")["chat"]["username"] = "mira_t"
    new.settle()
    new.wait(5)
    looks = new.looks()
    titles = ["New from Mira", "Draft for Mira"]
    assert [part for look, part in looks if look == "bold"] == [*titles, *new.labels()] and (
        "blockquote",
        "yo",
    ) in looks
    assert new.labels() == ["Send", "Copy to chat", "Say what to change", "Dismiss"]
    new.types("/inbox")
    new.tap("Mira")
    assert EXPLAINS in new.cards()[0]
    new.tap("Send")
    assert new.got() == ["yo"]


# --- an owner who is set up ---


def test_start_says_that_all_is_ready(harness: Harness) -> None:
    harness.types("/start")
    assert harness.looks()[0] == ("bold", "You're all set, Theo") and harness.labels() == ["Help"]
    assert welcomes(harness) == [] and harness.telegram.typed == {
        min(harness.telegram.typed): "/start " + code(harness)
    }
    harness.types("/status")
    assert not any("all set" in text for text in harness.told)


def code(harness: Harness) -> str:
    return harness.printed[0].split()[-1]


def test_start_doesnt_say_that_all_is_ready_if_it_isnt(harness: Harness) -> None:
    connects(harness)
    harness.types("/start")
    assert harness.looks()[0] == ("bold", "I can't reply for you") and "Chat Automation" in harness.told[-1]
    harness.connect(enabled=False)
    harness.settle()
    harness.types("/start")
    assert harness.told[-1].startswith("Disconnected\n") and not any("all set" in text for text in harness.told)


# --- what anyone can see ---


def test_the_description_says_where_the_code_is_and_then_that_the_bot_is_private(new: Harness) -> None:
    new.settle()
    before = new.telegram.description
    assert "./raven logs" in before and "pairing code" in before
    new.pair()
    after = new.telegram.description
    assert "private" in after and "code" not in after
    for text in (before, after):
        assert 0 < len(text) <= 512 and "Theo" not in text and code(new) not in text


def test_without_a_description_the_pairing_works(new: Harness) -> None:
    new.telegram.fail["setMyDescription"] = TelegramUnknownError("x")
    new.pair()
    assert open_step(new) == STEPS[1] and new.events("description_not_set")
    del new.telegram.fail["setMyDescription"]
    new.wait(5 * 60)
    assert new.telegram.description


ANYTHING: list[dict[str, Any]] = [
    {"text": "/start"},
    {"text": "/start 0123456789"},
    {"text": "/help"},
    {"text": "who are you?"},
    {"sticker": {"file_id": "x", "file_unique_id": "x", "emoji": "x"}},
    {"photo": [{"file_id": "x", "file_unique_id": "x"}]},
    {"contact": {"first_name": "X"}},
]


@pytest.mark.parametrize("sender", [STRANGER, OWNER])
def test_before_the_pairing_nobody_gets_an_answer(new: Harness, sender: int) -> None:
    who = {"id": sender, "type": "private", "first_name": "X"}
    for content in ANYTHING:
        body = {"message_id": new.telegram.next_id(), "date": int(new.now), "chat": who, "from": who}
        new.push("message", {**body, **content})
    new.press(1, "inbox:0", sender=sender)
    new.connect(owner=sender, can_reply=True)
    new.settle()
    new.wait(60)
    assert {method for method, _ in new.telegram.calls} == {"getMyDescription", "setMyDescription"}
