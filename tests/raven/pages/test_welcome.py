"""A new owner gets from the empty chat to their first draft: one welcome with three steps, until a draft is there."""

from typing import Any

import pytest

from raven.telegram.api import TelegramRejected, TelegramUnknown
from tests.raven.fake_telegram import OWNER
from tests.raven.stop import Stop
from tests.raven.world import MIRA, OWEN, STRANGER, World

LONGEST = 30  # The way to the first draft has fewer writes and fewer calls.
STEPS = ["1. Pair your account", "2. Connect me to your chats", "3. Get your first draft"]
EXPLAINS = "Send: the draft above goes out, exactly as it is."


def welcomes(world: World) -> list[int]:
    return [number for number, each in world.telegram.bot_chat.items() if "1. Pair your account" in each["text"]]


def open_step(world: World) -> str:
    """The bold step of the one welcome that is there. The ones before it are struck through."""
    [number] = welcomes(world)
    return step_in(world, number)


def step_in(world: World, number: int) -> str:
    looks = world.looks(number)
    assert looks[0] == ("bold", "Hi Theo, I'm Raven.")
    [step] = [part for look, part in looks[1:] if look == "bold"]
    assert [part for look, part in looks if look == "strikethrough"] == STEPS[: STEPS.index(step)]
    assert all(each in world.telegram.bot_chat[number]["text"].split("\n") for each in STEPS)
    return step


def connects(world: World, can_reply: bool = False) -> None:
    world.connect(can_reply=can_reply)
    world.settle()


# --- the steps ---


def test_the_welcome_leads_to_the_first_draft_and_goes_with_it(new: World) -> None:
    new.pair()
    assert open_step(new) == STEPS[1] and "open Settings, then Chat Automation" in new.told[-1]
    connects(new, can_reply=True)
    assert open_step(new) == STEPS[2] and "Try it now" in new.told[-1] and "Chat Automation" not in new.told[-1]
    assert len(new.told) == 1
    new.draft("yo")
    assert len(new.told) == 1 and EXPLAINS in new.told[0]


def test_without_the_right_to_reply_step_2_stays_open_and_says_so(new: World) -> None:
    new.pair()
    connects(new)
    assert open_step(new) == STEPS[1] and "I can't reply for you yet" in new.told[-1]
    connects(new, can_reply=True)
    assert open_step(new) == STEPS[2]


def test_a_new_owner_who_disconnects_is_back_at_step_2(new: World) -> None:
    new.pair()
    connects(new, can_reply=True)
    new.connect(enabled=False)
    new.settle()
    assert open_step(new) == STEPS[1] and len(new.told) == 1


def test_a_draft_that_cant_go_ends_the_welcome_only_when_it_can(new: World) -> None:
    new.pair()
    connects(new)
    new.draft("yo")
    assert open_step(new) == STEPS[1] and "Send" not in new.labels() and EXPLAINS not in new.cards()[0]
    connects(new, can_reply=True)
    assert welcomes(new) == [] and "Send" in new.labels() and EXPLAINS in new.cards()[0]


def test_a_question_before_the_first_draft_leaves_the_welcome(new: World) -> None:
    new.pair()
    connects(new, can_reply=True)
    new.claude.will_ask("Are you free on Saturday?")
    new.writes(MIRA, "saturday?")
    new.settle()
    new.wait(5)
    assert new.cards() and open_step(new) == STEPS[2]


def test_start_brings_the_welcome_again(new: World) -> None:
    new.pair()
    before = welcomes(new)
    new.types("/start")
    assert open_step(new) == STEPS[1] and welcomes(new) != before and new.telegram.typed.keys() == {min(before) - 1}


# --- the first card ---


def test_only_the_first_draft_explains_its_buttons(new: World) -> None:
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


@pytest.mark.parametrize(("username", "copy"), [("mira_t", "Copy to chat"), (None, "Copy text")])
def test_the_first_draft_explains_each_button_that_it_has_and_sends_only_the_draft(
    new: World, username: str | None, copy: str
) -> None:
    new.pair()
    connects(new, can_reply=True)
    new.claude.will("yo")
    new.writes(MIRA, "hi")["chat"]["username"] = username
    new.settle()
    new.wait(5)
    looks = new.looks()
    titles = ["New from Mira", "Draft for Mira"]
    assert [part for look, part in looks if look == "bold"] == [*titles, *new.labels()] and (
        "blockquote",
        "yo",
    ) in looks
    assert new.labels() == ["Send", copy, "Say what to change", "Dismiss"]
    new.types("/inbox")
    new.tap("Mira")
    assert EXPLAINS in new.cards()[0]
    new.tap("Send")
    assert new.got() == ["yo"]


# --- an owner who is set up ---


def test_an_owner_from_before_the_welcome_sees_no_steps(world: World) -> None:
    world.start()
    world.settle()
    assert welcomes(world) == [] and world.told[-1].startswith("Connected\n")
    world.draft("yo")
    assert EXPLAINS not in world.cards()[0]


def test_start_says_that_all_is_ready(world: World) -> None:
    world.types("/start")
    assert world.looks()[0] == ("bold", "You're all set, Theo") and world.labels() == ["Help"]
    assert welcomes(world) == [] and world.telegram.typed == {min(world.telegram.typed): "/start " + code(world)}
    world.types("/status")
    assert not any("all set" in text for text in world.told)


def code(world: World) -> str:
    return world.printed[0].split()[-1]


def test_start_doesnt_say_that_all_is_ready_if_it_isnt(world: World) -> None:
    connects(world)
    world.types("/start")
    assert world.looks()[0] == ("bold", "I can't reply for you") and "Chat Automation" in world.told[-1]
    world.connect(enabled=False)
    world.settle()
    world.types("/start")
    assert world.told[-1].startswith("Disconnected\n") and not any("all set" in text for text in world.told)


# --- a stop ---


@pytest.mark.parametrize("after", [False, True])
@pytest.mark.parametrize("nth", range(1, LONGEST))
@pytest.mark.parametrize("what", ["write", "call"])
def test_a_stop_at_any_moment_loses_no_step_and_shows_none_twice(
    new: World, monkeypatch: pytest.MonkeyPatch, what: str, nth: int, after: bool
) -> None:
    stop, twice = Stop(new, monkeypatch), 0
    getattr(stop, f"at_{what}")(nth, after)

    def go_on() -> None:
        """If the app has stopped just now, start it again."""
        nonlocal twice
        if stop.happened:
            stop.happened = False
            # Telegram showed it, and the app couldn't note its number. Nobody can tell then if it is there.
            twice = [method for method, _ in new.telegram.calls][-1:].count("sendMessage")
            stop.restart()

    def check(step: str) -> None:
        there = welcomes(new)
        assert step_in(new, there[-1]) == step and len(there) <= 1 + twice

    code = new.printed[-1].split()[-1]
    new.tell_bot(f"/start {code}")
    new.settle()
    go_on()
    if new.bot.parts.app.now.owner is None:  # It stopped before it knew them, so the terminal has a new code.
        new.pair()
    check(STEPS[1])
    connects(new, can_reply=True)
    go_on()
    check(STEPS[2])
    new.draft("yo")
    go_on()
    new.wait(5)
    assert len(welcomes(new)) <= twice
    assert EXPLAINS in new.cards()[-1] and len(new.cards()) <= 1 + twice
    new.draft("yes", text="and now?")
    go_on()
    new.wait(5)
    assert EXPLAINS not in new.cards()[-1]


@pytest.mark.parametrize("nth", range(1, LONGEST))
def test_the_buttons_are_explained_once_also_if_the_first_card_goes_while_the_app_is_off(
    new: World, monkeypatch: pytest.MonkeyPatch, nth: int
) -> None:
    new.pair()
    connects(new, can_reply=True)
    stop = Stop(new, monkeypatch)
    stop.at_write(nth, after=True)
    new.draft("yo")
    new.owner_writes(MIRA, "done")
    stop.restart()
    new.draft("hey", person=OWEN)
    sent = [params["text"] for method, params in new.telegram.calls if method == "sendMessage"]
    assert [EXPLAINS in text for text in sent].count(True) == 1 and welcomes(new) == []


# --- what anyone can see ---


def test_the_description_says_where_the_code_is_and_then_that_the_bot_is_private(new: World) -> None:
    new.settle()
    before = new.telegram.description
    assert "./raven logs" in before and "pairing code" in before
    new.pair()
    after = new.telegram.description
    assert "private" in after and "code" not in after
    for text in (before, after):
        assert 0 < len(text) <= 512 and "Theo" not in text and code(new) not in text


def test_the_description_is_set_only_if_it_is_another_one(new: World) -> None:
    new.ready()
    new.start()
    new.settle()
    assert [method for method, _ in new.telegram.calls].count("setMyDescription") == 2


@pytest.mark.parametrize(("error", "again"), [(TelegramRejected(400), False), (TelegramUnknown("x"), True)])
def test_without_a_description_the_pairing_works(new: World, error: Exception, again: bool) -> None:
    new.telegram.fail["setMyDescription"] = error
    new.pair()
    assert open_step(new) == STEPS[1] and new.events("description_not_set")
    del new.telegram.fail["setMyDescription"]
    new.wait(5 * 60)
    assert bool(new.telegram.description) == again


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
def test_before_the_pairing_nobody_gets_an_answer(new: World, sender: int) -> None:
    who = {"id": sender, "type": "private", "first_name": "X"}
    for content in ANYTHING:
        body = {"message_id": new.telegram.next_id(), "date": int(new.now), "chat": who, "from": who}
        new.push("message", {**body, **content})
    new.press(1, "inbox:0", sender=sender)
    new.connect(owner=sender, can_reply=True)
    new.settle()
    new.wait(60)
    assert {method for method, _ in new.telegram.calls} == {"getMyDescription", "setMyDescription"}
