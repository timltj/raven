"""One message when nothing can go on, and it goes when all is well again."""

from raven.core.events import Why
from tests.raven.harness import CONNECTION, MIRA, OWEN, Harness

LIMIT = "Claude's limit is reached"


def troubles(harness: Harness) -> list[str]:
    return [text for text in harness.told if "answers wait" in text or ".env" in text]


def writes(harness: Harness, person: int, text: str = "hi") -> None:
    harness.writes(person, text)
    harness.settle()
    harness.wait(5)


def test_the_limit_gives_one_message_for_all_chats_and_the_work_goes_on_by_itself(harness: Harness) -> None:
    harness.claude.will_fail(Why.PLAN_LIMIT, times=8)
    writes(harness, MIRA)
    writes(harness, OWEN)
    for _ in range(3):
        harness.wait(5 * 60)
    assert len(troubles(harness)) == 1 and troubles(harness)[0].startswith(LIMIT)
    assert len([text for text in harness.telegram.sounds if LIMIT in text]) == 1
    assert len(harness.events("trouble_told")) == 1
    harness.wait(5 * 60)
    assert (
        troubles(harness) == [] and harness.cards("Mira") and harness.cards("Owen") and harness.events("trouble_over")
    )


def test_a_restart_doesnt_say_it_again_and_still_takes_it_away(harness: Harness) -> None:
    harness.claude.will_fail(Why.SERVICE_DOWN, times=2)
    writes(harness, MIRA)
    harness.start()
    harness.wait(5 * 60)
    assert len(troubles(harness)) == 1 and len(harness.events("trouble_told")) == 1
    harness.start()
    harness.wait(5 * 60)
    assert troubles(harness) == [] and harness.cards()


def test_a_run_that_fails_for_itself_is_no_trouble(harness: Harness) -> None:
    harness.claude.will_fail(Why.DECLINED)
    writes(harness, MIRA)
    assert troubles(harness) == []


def test_it_comes_back_each_day_while_it_lasts_because_telegram_can_have_deleted_it(harness: Harness) -> None:
    harness.claude.will_fail(Why.PLAN_LIMIT, times=1000)
    writes(harness, MIRA)
    for message in list(harness.telegram.bot_chat):
        harness.telegram.owner_deletes(message)
    harness.wait(23 * 3600)
    assert troubles(harness) == []
    harness.wait(3600)
    assert len(troubles(harness)) == 1
    harness.wait(24 * 3600)
    assert len(troubles(harness)) == 1 and len(harness.events("trouble_told")) == 3  # The new one took its place.
    harness.claude.results.clear()
    harness.wait(5 * 60)
    assert troubles(harness) == [] and harness.events("trouble_over")


def disconnected(harness: Harness) -> list[str]:
    return [text for text in harness.told if text.startswith("Disconnected\n")]


def test_the_message_that_the_bot_is_disconnected_comes_back_each_day_too(harness: Harness) -> None:
    harness.connect(enabled=False)
    harness.settle()
    for message in list(harness.telegram.bot_chat):
        harness.telegram.owner_deletes(message)
    harness.wait(23 * 3600)
    assert disconnected(harness) == []
    harness.telegram.sounds.clear()
    harness.wait(3600)
    assert len(disconnected(harness)) == 1 and harness.telegram.sounds == disconnected(harness)
    harness.start()
    harness.wait(24 * 3600)
    assert len(disconnected(harness)) == 1  # The new one took its place.
    harness.connect(can_reply=True)
    harness.settle()
    harness.wait(24 * 3600)
    assert disconnected(harness) == [] and any(text.startswith("Connected\n") for text in harness.told)


def test_a_disconnection_that_only_the_status_saw_is_told_and_goes_too(harness: Harness) -> None:
    harness.telegram.connections[CONNECTION]["is_enabled"] = False  # The update about it never came.
    harness.types("/status")
    assert len(disconnected(harness)) == 1
    harness.telegram.connections[CONNECTION]["is_enabled"] = True
    harness.types("/status")
    assert disconnected(harness) == []
