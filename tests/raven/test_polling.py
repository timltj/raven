"""An update that comes twice changes nothing, and a stop at any moment loses nothing."""

import copy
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


def test_the_wait_for_telegram_is_never_longer_than_the_next_work(harness: Harness) -> None:
    harness.settle()
    assert harness.telegram.waits[-1] == 25
    harness.writes(MIRA, "hi")
    harness.bot.step()
    harness.bot.step()
    assert harness.telegram.waits[-1] == 5
