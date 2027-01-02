"""An update that comes twice changes nothing, and a stop at any moment loses nothing."""

import copy
from threading import Event, Timer
from typing import Any

import pytest

from raven.telegram.api import TelegramUnknownError
from tests.raven.crash import patch_writes
from tests.raven.harness import MIRA, OWEN, Harness


def files(harness: Harness) -> dict[str, bytes]:
    """All files but the number of the next update, and the one of what is forgotten: a deletion that comes twice deletes
    the traces twice."""
    return {
        str(path.relative_to(harness.data)): path.read_bytes()
        for path in harness.data.rglob("*")
        if path.is_file() and path.name not in ("app.json", "traces.json")
    }


def test_updates_that_come_twice_change_nothing(harness: Harness) -> None:
    """Telegram gives a batch again if the app stopped before it wrote the next number."""
    harness.draft("yo")
    harness.claude.hold()
    first, second = harness.writes(OWEN, "one"), harness.writes(OWEN, "two")
    harness.edits(first, "ONE")
    harness.deletes(second)
    harness.tell_bot("more fun", reply_to=max(harness.telegram.bot_chat))
    number, batch = harness.bot.parts.app.now.next_update, copy.deepcopy(harness.telegram.queue)
    harness.settle()
    before, told = files(harness), list(harness.told)
    for _ in range(2):
        harness.telegram.queue = copy.deepcopy(batch)
        harness.bot.parts.app.change(next_update=number)
        harness.settle()
    assert (files(harness), harness.told) == (before, told)
    harness.claude.release()
    harness.settle()
    harness.wait(5)
    assert [request.data["person"] for request in harness.claude.requests] == ["Mira", "Owen"]
    assert harness.asked() == [("person", "ONE")]
    [prompt] = harness.agent.sdk.prompts
    assert prompt.endswith("\nmore fun")


@pytest.mark.parametrize("nth", [1, 2, 5])
def test_a_stop_at_any_write_loses_nothing(harness: Harness, nth: int, monkeypatch: pytest.MonkeyPatch) -> None:
    """The disk is full from the nth write on. Then the app starts again on what is there."""
    from raven.core.storage import write_whole

    count = 0

    def full(*args: Any) -> None:
        nonlocal count
        count += 1
        if count >= nth:
            raise OSError("full")
        write_whole(*args)

    first = harness.writes(MIRA, "one")
    harness.settle()
    harness.edits(first, "ONE")
    harness.writes(MIRA, "two")
    harness.writes(OWEN, "hey")
    with monkeypatch.context() as patch:
        patch_writes(patch, full)
        harness.settle()
    harness.start()
    harness.settle()
    harness.wait(5)
    asked = {
        request.data["person"]: [each["text"] for each in request.data["messages"]]
        for request in harness.claude.requests
    }
    assert asked == {"Mira": ["ONE", "two"], "Owen": ["hey"]}
    assert len(harness.cards()) == len(harness.cards("Owen")) == 1


def test_an_update_that_nobody_can_read_does_not_stop_the_others(harness: Harness) -> None:
    harness.expects_bugs = True
    harness.push("business_message", {"business_connection_id": "conn-owner", "chat": {"id": MIRA}, "text": "HUSH"})
    harness.writes(OWEN, "hey")
    harness.settle()
    assert harness.events("update_unreadable") and harness.events("message_stored")
    assert "HUSH" not in "\n".join(harness.log) + harness.stored()


def test_a_tap_waits_until_no_message_is_left_to_read(harness: Harness) -> None:
    """A newer message can make the card old."""
    harness.draft("yo")
    message, data = harness.button("Say what to change")
    harness.press(message, data)
    for number in range(100):  # Telegram gives no more than 100 updates at once.
        harness.owner_writes(OWEN, f"{number}")
    harness.owner_writes(MIRA, "hey")
    harness.settle()
    assert harness.telegram.toasts == ["This card is old."]


def test_a_tap_counts_once_also_if_telegram_fails(harness: Harness) -> None:
    harness.draft("yo")
    message, data = harness.button("Say what to change")
    harness.telegram.fail["answerCallbackQuery"] = TelegramUnknownError("x")
    harness.press(message, data)
    harness.settle()
    del harness.telegram.fail["answerCallbackQuery"]
    harness.settle()
    assert len([text for text in harness.told if "What should I change" in text]) == 1


def test_an_old_number_does_not_hide_new_messages(harness: Harness) -> None:
    """After a quiet week, Telegram starts again at a random number, which can be lower."""
    harness.now += 8 * 24 * 3600
    harness._update_id = 0
    harness.draft("yo")
    assert harness.cards()


@pytest.mark.parametrize("file", ["state.json", "history.jsonl"])
def test_a_damaged_file_is_set_aside_and_the_app_goes_on(harness: Harness, file: str) -> None:
    harness.draft("yo")
    path = harness.data / f"chats/{MIRA}/{file}"
    path.write_text('{"HUSH": ')
    harness.start()
    harness.draft("two", text="hello?")
    assert harness.cards()[-1].endswith("two") or "Someone" in harness.told[-1]
    assert path.with_name(f"{file}.damaged").exists() and harness.events("file_damaged")
    assert "HUSH" not in "\n".join(harness.log)


def test_the_loop_goes_on_while_telegram_waits_for_an_update(harness: Harness) -> None:
    """Else a draft begins late, and its card comes late. Telegram can even wait longer than it was asked to."""
    harness.settle()
    assert harness.telegram.waits[-1] == 10
    harness.writes(MIRA, "how was ur day")
    harness.settle()
    harness.telegram.holds = True
    harness.now += 5
    while not harness.cards():
        harness.bot.step()
    harness.writes(MIRA, "hello?")
    while len(harness.events("message_stored")) < 2:
        harness.bot.step()


def test_after_a_look_that_failed_the_loop_reads_all_before_it_goes_on(harness: Harness) -> None:
    """A short wait without an answer says nothing then: messages can be left there, and a tap or the digest needs them."""
    harness.settle()
    harness.telegram.fail["getUpdates"] = TelegramUnknownError("x")
    harness.settle()
    del harness.telegram.fail["getUpdates"]
    harness.telegram.waits.clear()
    harness.settle()
    assert harness.telegram.waits[:2] == [0, 10]


def test_after_a_sleep_the_digest_waits_for_the_messages_of_the_night(
    harness: Harness, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The connection that waited is dead, and doesn't say so for some seconds."""
    harness.draft("yo")
    harness.go("2026-12-26 21:00")
    is_over, really_call = Event(), harness.telegram.call

    def call(method: str, **params: Any) -> Any:
        if method == "getUpdates" and not is_over.is_set():
            is_over.wait()
            raise TelegramUnknownError("x")
        return really_call(method, **params)

    harness.claude.hold()  # Something goes on, so the loop is quick.
    harness.writes(OWEN, "hey")
    harness.settle()
    harness.wait(5)
    monkeypatch.setattr(harness.telegram, "call", call)
    harness.telegram.holds = True
    harness.bot.step()
    harness.at("2026-12-28 09:00")
    harness.owner_writes(MIRA, "answered on the phone")
    Timer(1, is_over.set).start()
    with pytest.raises(TelegramUnknownError):
        harness.bot.step()
    assert len(harness.events("digest_told")) == 1
    harness.telegram.holds = False
    harness.settle()
    assert len(harness.events("digest_told")) == 2
    assert not [text for text in harness.told if text.startswith("Today") and "Mira" in text]


def test_an_answer_from_before_a_sleep_is_not_the_last_word(harness: Harness) -> None:
    """It can come only after the sleep. A tap in it could be older than a message that makes its card old."""
    harness.draft("yo")
    message, data = harness.button("Say what to change")
    harness.claude.hold()  # Something goes on, so the loop is quick.
    harness.writes(OWEN, "hey")
    harness.settle()
    harness.wait(5)
    harness.telegram.holds = True
    harness.bot.step()
    harness.now += 3600
    harness.press(message, data)
    harness.telegram.waits.clear()
    while not harness.telegram.waits:
        harness.bot.step()
    assert harness.telegram.waits == [0]


def test_a_clock_that_is_behind_delays_no_draft(harness: Harness) -> None:
    """The one of a container stands still while the computer sleeps. Then Telegram's time is ahead of it."""
    body = harness.message(MIRA, MIRA, text="how was ur day")
    harness.push("business_message", {**body, "date": body["date"] + 500})
    harness.settle()
    harness.wait(4)
    assert harness.cards() == []
    harness.wait(1)
    assert harness.cards()
