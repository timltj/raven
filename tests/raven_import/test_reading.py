"""Claude reads each chat once for its first memory, in a side session without tools, and only as much as the owner said."""

from typing import Any

import pytest

from tests.raven.fake_sdk import Ends
from tests.raven.fake_telegram import OWNER
from tests.raven.harness import MIRA, MIRA_TWO, OWEN, PRIYA
from tests.raven_import.fake_export import Move, asked

FIRST = {"memory": "- FIRST: likes PRIVATE-tennis (110)\n", "gone": []}
SECOND = {"memory": "- SECOND (110)\n", "gone": []}


def fails(status: int) -> Ends:
    """With this answer of the API."""
    return Ends({"is_error": True, "api_error_status": status})


LIMIT, TOKEN, OTHER = (fails(each) for each in (429, 401, 400))


def claude(move: Move, *results: Any) -> None:
    """What the next side sessions do, one after the other."""
    for each in results:
        move.sdk.side_will(each)


def memory(move: Move, chat: int = MIRA) -> str:
    path = move.data / f"chats/{chat}/memory/MEMORY.md"
    return path.read_text() if path.exists() else ""


@pytest.fixture
def four(move: Move) -> Move:
    """Four chats are in the new volume. Mira's is the longest one, then Owen's."""
    move.export.says(OWEN, OWEN, 105, "2026-12-21 10:06", "x")
    for person, number in ((PRIYA, 120), (MIRA_TWO, 130)):
        move.export.says(person, person, number, "2026-12-24 10:00", "x")
        move.export.says(person, OWNER, number + 1, "2026-12-24 10:01", "y")
    for number in range(111, 114):
        move.export.says(MIRA, OWNER, number, "2026-12-25 09:30", "z")
    move.save()
    move.run("list")
    move.owner_checks()
    assert "4 chats" in move.run("fill")
    return move


def test_two_chats_come_first_and_the_rest_only_when_the_owner_says_so(four: Move) -> None:
    said = four.run("two")
    assert four.read == [6, 3]
    assert "2 chats with 4 messages are left" in said and "$0.02" in said
    assert "REFUSED" in four.run("two") and len(four.read) == 2
    assert "4 of 4 chats are read" in four.run("rest")
    assert four.read == [6, 3, 2, 2]


def test_each_side_session_knows_only_its_chat_and_has_no_tool(four: Move) -> None:
    four.run("two")
    first, second = four.sdk.sides
    assert "PRIVATE-A" in first.text and "PRIVATE-A" not in second.text
    assert "surname" not in first.text and asked(first)["learn_after"] == 0
    assert [side.options.allowed_tools for side in four.sdk.sides] == [[], []]


def test_the_reading_waits_for_the_plan_and_goes_on_by_itself(four: Move) -> None:
    claude(four, FIRST, LIMIT, LIMIT, SECOND)
    before = four.now
    said = four.run("two")
    assert "2 of 4 chats are read" in said and "go on by myself" in said and "Claude works again" in said
    assert four.now - before == 2 * 5 * 60
    assert four.read == [6, 3, 3, 3]  # Mira's chat only once.
    assert "SECOND" in memory(four, OWEN)


def test_what_only_the_owner_can_change_stops_the_reading(four: Move) -> None:
    claude(four, FIRST, TOKEN)
    said = four.run("two")
    assert said.startswith("REFUSED") and "token" in said
    assert "2 of 4 chats are read" in four.run("two") and four.read == [6, 3, 3]


def test_a_chat_that_fails_again_and_again_doesnt_stop_the_others(four: Move) -> None:
    four.sdk.learns_with = lambda side: OTHER if "PRIVATE-A" in side.text else FIRST
    assert "1 of 4 chats are read" in (said := four.run("two")) and "1 chats could not be read" in said
    assert "3 of 4 chats are read" in four.run("rest")
    four.sdk.learns_with = lambda side: FIRST
    assert "4 of 4 chats are read" in four.run("rest")


def test_a_chat_can_be_read_again_with_all_of_its_messages(move: Move) -> None:
    move.export.chats[OWEN].said.clear()
    for number in range(300):
        move.export.says(OWEN, OWNER if number % 2 else OWEN, 1000 + number, "2026-12-25 10:00", "x")
    move.save()
    move.run("list")
    move.owner_checks()
    move.run("fill")
    claude(move, FIRST, FIRST)
    move.run("two")
    assert "REFUSED" not in move.run("again", which=str(OWEN))
    claude(move, SECOND)
    move.run("rest")
    assert move.read[2:] == [300]
    assert "SECOND" in memory(move, OWEN) and "FIRST" in memory(move, MIRA)
    move.run("again", which="all")
    move.run("rest")
    assert move.read[3:] == [300, 3]
