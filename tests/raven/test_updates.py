"""An update that comes twice changes nothing, and a stop at any moment loses nothing."""

import copy
from typing import Any

import pytest

from raven.telegram.api import TelegramUnknown
from tests.raven.stop import patch_writes
from tests.raven.world import MIRA, OWEN, World


def files(world: World) -> dict[str, bytes]:
    """All files but the number of the next update, and the one of what is forgotten: a deletion that comes twice deletes
    the traces twice."""
    return {
        str(path.relative_to(world.data)): path.read_bytes()
        for path in world.data.rglob("*")
        if path.is_file() and path.name not in ("app.json", "traces.json")
    }


def test_updates_that_come_twice_change_nothing(world: World) -> None:
    """Telegram gives a batch again if the app stopped before it wrote the next number."""
    world.draft("yo")
    world.claude.hold()
    first, second = world.writes(OWEN, "one"), world.writes(OWEN, "two")
    world.edits(first, "ONE")
    world.deletes(second)
    world.tell_bot("more fun", reply_to=max(world.telegram.bot_chat))
    number, batch = world.bot.parts.app.now.next_update, copy.deepcopy(world.telegram.queue)
    world.settle()
    before, told = files(world), list(world.told)
    for _ in range(2):
        world.telegram.queue = copy.deepcopy(batch)
        world.bot.parts.app.change(next_update=number)
        world.settle()
    assert (files(world), world.told) == (before, told)
    world.claude.release()
    world.settle()
    world.wait(5)
    assert [request.data["person"] for request in world.claude.requests] == ["Mira", "Owen"]
    assert world.asked() == [("person", "ONE")]
    [prompt] = world.agent.sdk.prompts
    assert prompt.endswith("\nmore fun")


def test_a_message_that_comes_twice_keeps_its_first_words_and_makes_no_run(world: World) -> None:
    body = world.writes(MIRA, "one")
    world.settle()
    world.wait(5)
    world.push("business_message", body)
    world.settle()
    world.wait(5)
    assert len(world.claude.requests) == 1 and world.events("message_repeated")


@pytest.mark.parametrize("nth", range(1, 10))
def test_a_stop_at_any_write_loses_nothing(world: World, nth: int, monkeypatch: pytest.MonkeyPatch) -> None:
    """The disk is full from the nth write on. Then the app starts again on what is there."""
    from raven.core.files import write_whole

    count = 0

    def full(*args: Any) -> None:
        nonlocal count
        count += 1
        if count >= nth:
            raise OSError("full")
        write_whole(*args)

    first = world.writes(MIRA, "one")
    world.settle()
    world.edits(first, "ONE")
    world.writes(MIRA, "two")
    world.writes(OWEN, "hey")
    with monkeypatch.context() as patch:
        patch_writes(patch, full)
        world.settle()
    world.start()
    world.settle()
    world.wait(5)
    asked = {
        request.data["person"]: [each["text"] for each in request.data["messages"]] for request in world.claude.requests
    }
    assert asked == {"Mira": ["ONE", "two"], "Owen": ["hey"]}
    assert len(world.cards()) == len(world.cards("Owen")) == 1


def test_a_full_disk_after_a_run_does_not_pay_for_it_twice(world: World, monkeypatch: pytest.MonkeyPatch) -> None:
    from raven.chats import chats

    def full(*args: Any) -> None:
        raise OSError("full")

    world.claude.hold()
    world.draft("yo")
    world.claude.release()
    with monkeypatch.context() as patch:
        patch.setattr(chats, "write_whole", full)
        world.settle()
    assert world.cards() == []
    world.settle()
    assert world.cards() == ["Draft for Mira\n\nyo"] and len(world.claude.requests) == 1


def test_an_update_that_nobody_can_read_does_not_stop_the_others(world: World) -> None:
    world.expects_bugs = True
    world.push("business_message", {"business_connection_id": "conn-owner", "chat": {"id": MIRA}, "text": "HUSH"})
    world.writes(OWEN, "hey")
    world.settle()
    assert world.events("update_unreadable") and world.events("message_stored")
    assert "HUSH" not in "\n".join(world.log) + world.stored()


def test_a_tap_waits_until_no_message_is_left_to_read(world: World) -> None:
    """A newer message can make the card old."""
    world.draft("yo")
    message, data = world.button("Say what to change")
    world.press(message, data)
    for number in range(100):  # Telegram gives no more than 100 updates at once.
        world.owner_writes(OWEN, f"{number}")
    world.owner_writes(MIRA, "hey")
    world.settle()
    assert world.telegram.toasts == ["This card is old."]


def test_a_tap_counts_once_also_if_telegram_fails(world: World) -> None:
    world.draft("yo")
    message, data = world.button("Say what to change")
    world.telegram.fail["answerCallbackQuery"] = TelegramUnknown("x")
    world.press(message, data)
    world.settle()
    del world.telegram.fail["answerCallbackQuery"]
    world.settle()
    assert len([text for text in world.told if "What should I change" in text]) == 1


def test_an_old_number_does_not_hide_new_messages(world: World) -> None:
    """After a quiet week, Telegram starts again at a random number, which can be lower."""
    world.now += 8 * 24 * 3600
    world._update_id = 0
    world.draft("yo")
    assert world.cards()


@pytest.mark.parametrize("file", ["state.json", "history.jsonl"])
def test_a_damaged_file_is_set_aside_and_the_app_goes_on(world: World, file: str) -> None:
    world.draft("yo")
    path = world.data / f"chats/{MIRA}/{file}"
    path.write_text('{"HUSH": ')
    world.start()
    world.draft("two", text="hello?")
    assert world.cards()[-1].endswith("two") or "Someone" in world.told[-1]
    assert path.with_name(f"{file}.damaged").exists() and world.events("file_damaged")
    assert "HUSH" not in "\n".join(world.log)


def test_the_wait_for_telegram_is_never_longer_than_the_next_work(world: World) -> None:
    world.settle()
    assert world.telegram.waits[-1] == 25
    world.writes(MIRA, "hi")
    world.bot.step()
    world.bot.step()
    assert world.telegram.waits[-1] == 5
