"""The log: named events with fields, and no way for a free text to get in."""

from typing import Any

import pytest

from raven.core import events as E
from raven.core.events import Severity, Why, catalogue
from raven.core.log import Log, NotLoggable
from raven.telegram.api import TelegramRejected
from tests.raven.world import World

AT = 1798351205  # 27 Dec 2026, 14:00:05 in Perth.


def make(lines: list[str], **options: Any) -> Log:
    return Log(lines.append, lambda: AT, "SECRET", **options)


def test_an_event_is_one_line_with_time_severity_code_name_and_fields() -> None:
    lines: list[str] = []
    make(lines).event(E.RUN_FAILED, why=Why.UNUSABLE, seconds=1.234, steps=3, goes_on=True)
    assert lines == [
        "2026-12-27 14:00:05  ERROR    [RUN-003]     run_failed          why=unusable seconds=1.23 steps=3 goes_on=yes"
    ]


def test_the_pairing_event_has_the_code_that_the_owner_chose() -> None:
    lines: list[str] = []
    make(lines).event(E.ACCOUNT_PAIRED)
    assert lines == ["2026-12-27 14:00:05  INFO     [AUTH-001]    account_paired"]


@pytest.mark.parametrize("value", ["hello", "reply", b"x", ["a"], None, 91234567, 2.5e9, -98765432])
def test_a_field_that_can_hold_a_private_text_or_number_is_refused(value: Any) -> None:
    lines: list[str] = []
    with pytest.raises(NotLoggable) as refused:
        make(lines).event(E.RUN_FAILED, why=value)
    assert lines == [] and "hello" not in str(refused.value) and "91234567" not in str(refused.value)


def test_a_chat_is_a_short_code_that_needs_the_secret_of_this_installation() -> None:
    lines: list[str] = []
    log = make(lines)
    log.event(E.CHAT_DELETED, chat=2001)
    assert log.code_of(2001) in lines[0] and "2001" not in lines[0]
    assert log.code_of(2001) != log.code_of(2002)
    assert log.code_of(2001) != Log(lines.append, lambda: AT, "OTHER").code_of(2001)


def test_all_events_of_one_run_have_its_id_and_its_chat() -> None:
    lines: list[str] = []
    log = make(lines)
    one, two = log.in_run(2001), log.in_run(2001)
    one.event(E.RUN_STARTED)
    one.event(E.RUN_FINISHED)
    two.event(E.RUN_STARTED)
    log.in_run(2001, one.run_id).event(E.CARD_SHOWN)  # Such as a card that is shown after a restart.
    ids = [line.split("run=")[1].split()[0] for line in lines]
    assert ids[0] == ids[1] == ids[3] != ids[2]
    assert all(f"chat={log.code_of(2001)}" in line for line in lines)


def test_a_run_id_cannot_carry_a_text() -> None:
    with pytest.raises(NotLoggable):
        make([]).in_run(2001, "hello mira")


def test_an_error_gives_its_type_and_its_places_and_never_its_text() -> None:
    lines: list[str] = []
    try:
        raise ValueError("PRIVATE-WORDS")
    except ValueError as error:
        make(lines).event(E.APP_CRASHED, error=error)
    assert "error=ValueError at=test_log.py:" in lines[0] and "PRIVATE" not in lines[0]


def test_a_higher_severity_can_be_chosen_and_the_last_error_is_still_heard() -> None:
    lines: list[str] = []
    heard: list[str] = []
    log = make(lines, lowest=Severity.CRITICAL, on_error=lambda event: heard.append(event.code))
    log.event(E.RUN_STARTED)
    log.in_run(1).event(E.RUN_FAILED)
    assert lines == [] and heard == ["RUN-003"]


def test_each_code_and_each_name_is_there_once_and_has_a_meaning() -> None:
    events = catalogue()
    assert len({event.code for event in events}) == len({event.name for event in events}) == len(events) > 20
    areas = "APP AUTH CONN TG MSG CHAT JOB RUN MEM CARD SEND AGENT FILE TRACE ALERT".split()
    for event in events:
        area, _, number = event.code.partition("-")
        assert area in areas and len(number) == 3 and number.isdecimal()
        assert event.name == event.name.lower() and " " not in event.name
        assert event.meaning.endswith(".")


GONE = {
    "ALERT": [5],
    "ASSIST": range(1, 21),
    "CHAT": [3, 4, 5],
    "LOCK": [1, 2, 3],
    "MEM": [1, 2, 3, 4, 6, 7],
    "SESS": [1, 2, 3],
}


def test_no_event_has_a_code_of_one_that_is_gone() -> None:
    """Someone can have an older log, and there the code has its old meaning."""
    gone = {f"{area}-{number:03}" for area, numbers in GONE.items() for number in numbers}
    assert gone & {event.code for event in catalogue()} == set()


@pytest.mark.parametrize("why", [Why.UNUSABLE, Why.PLAN_LIMIT, Why.SERVICE_DOWN])
def test_a_failed_run_says_what_it_took(world: World, why: Why) -> None:
    world.claude.will_fail(why)
    world.draft()
    [line] = world.events("run_failed", "claude_unavailable")
    assert f"why={why.value} " in line and "steps=2 cost=0.01" in line and "seconds=" in line


def test_an_answer_that_telegram_refuses_has_a_code_of_its_own(world: World) -> None:
    world.telegram.fail["sendMessage"] = TelegramRejected(400)
    world.types("who waits?")
    assert world.events("card_refused") == []
    assert "[TG-" in world.events("message_refused")[0]
