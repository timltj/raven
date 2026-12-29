"""Claude reads each chat once for its first memory, in a side session without tools, and only as much as the owner said."""

import os
import shutil
from typing import Any

import pytest

from raven_interface.work import INDEX
from tests.raven.fake_sdk import Ends
from tests.raven.fake_telegram import OWNER
from tests.raven.world import MIRA, MIRA_TWO, OWEN, PRIYA
from tests.raven_import.made_up import Move, asked
from tests.raven_import.test_stops import Stopped

FIRST = {"memory": "- FIRST: likes PRIVATE-tennis (110)\n", "gone": []}
SECOND = {"memory": "- SECOND (110)\n", "gone": []}
DECLINED = Ends({"stop_reason": "refusal"})


def fails(status: int) -> Ends:
    """With this answer of the API."""
    return Ends({"is_error": True, "api_error_status": status})


LIMIT, DOWN, TOKEN, MODEL, OTHER = (fails(each) for each in (429, 500, 401, 404, 400))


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


def test_the_rest_never_comes_before_the_first_two(four: Move) -> None:
    assert "REFUSED" in four.run("rest") and four.read == []


def test_nothing_is_read_before_anything_came_in(move: Move) -> None:
    move.save()
    for step in ("two", "rest"):
        assert "REFUSED" in move.run(step)
    move.run("list")
    assert "REFUSED" in move.run("two") and move.sdk.sides == []


def test_each_side_session_knows_only_its_chat_and_has_no_tool(four: Move) -> None:
    four.run("two")
    first, second = four.sdk.sides
    assert "PRIVATE-A" in first.text and "PRIVATE-A" not in second.text
    assert "surname" not in first.text and asked(first)["learn_after"] == 0
    assert [side.options.allowed_tools for side in four.sdk.sides] == [[], []]


def test_the_agent_has_the_memory_at_the_first_start_and_learns_only_what_is_new(four: Move) -> None:
    claude(four, FIRST, FIRST)
    for step in ("two", "rest"):
        four.run(step)
    world = four.start()
    memory = world.agent.folder / "work/memory"
    assert (memory / f"mira-{MIRA}.md").read_text() == FIRST["memory"] and "mira" in (memory / INDEX).read_text()
    world.draft("ok", text="yo")
    assert world.claude.requests[-1].data["memory"] == FIRST["memory"]
    world.agent.sdk.sides.clear()
    world.go("2026-12-26 20:00")
    assert [each.data["learn_after"] for each in world.agent.sdk.sides if "learn_after" in each.data] == [113]
    world.go("2026-12-26 21:01")
    assert "Owen" not in str(world.told)  # The digest doesn't name every chat of the import.


def test_the_older_messages_are_nowhere_after_the_reading(move: Move) -> None:
    move.export.chats[OWEN].said.clear()
    for number in range(2100):
        move.export.says(OWEN, OWNER if number % 2 else OWEN, 1000 + number, "2026-12-25 10:00", f"word{number}.")
    move.save()
    move.run("list")
    move.owner_checks()
    move.run("fill")
    move.run("two")
    assert move.read == [2000, 3]
    assert move.stored().count("word") == 200 and "word2099." in move.stored()
    assert not list(move.data.glob("chats/*/sessions/*"))


@pytest.mark.parametrize("problem", [LIMIT, DOWN])
def test_the_reading_waits_for_the_plan_and_goes_on_by_itself(four: Move, problem: Ends) -> None:
    claude(four, FIRST, problem, problem, problem, problem, SECOND)
    before = four.now
    said = four.run("two")
    assert "2 of 4 chats are read" in said and "go on by myself" in said and "Claude works again" in said
    assert four.now - before == 4 * 5 * 60
    assert four.read == [6, 3, 3, 3, 3, 3]  # Mira's chat only once.
    assert "SECOND" in memory(four, OWEN)


@pytest.mark.parametrize(("problem", "name"), [(TOKEN, "token"), (MODEL, "have the model")])
def test_what_only_the_owner_can_change_stops_the_reading(four: Move, problem: Ends, name: str) -> None:
    claude(four, FIRST, problem)
    said = four.run("two")
    assert said.startswith("REFUSED") and name in said
    assert "2 of 4 chats are read" in four.run("two") and four.read == [6, 3, 3]


def test_a_chat_that_fails_again_and_again_doesnt_stop_the_others(four: Move) -> None:
    four.sdk.learns_with = lambda side: OTHER if "PRIVATE-A" in side.text else FIRST
    assert "1 of 4 chats are read" in (said := four.run("two")) and "1 chats could not be read" in said
    assert "3 of 4 chats are read" in four.run("rest")
    four.sdk.learns_with = lambda side: FIRST
    assert "4 of 4 chats are read" in four.run("rest")


def test_an_engine_that_ends_in_the_middle_is_asked_again(four: Move) -> None:
    claude(four, RuntimeError("PRIVATE"), FIRST, FIRST)
    assert "2 of 4 chats are read" in four.run("two") and "FIRST" in memory(four)


def test_a_chat_that_claude_never_reads_leaves_its_latest_200_messages_to_the_app(move: Move) -> None:
    for number in range(300):
        move.export.says(OWEN, OWEN, 1000 + number, "2026-12-25 10:00", f"word{number}.")
    claude(move, DECLINED, FIRST, DECLINED)
    move.fill()
    assert move.stored().count("word") == 200


def test_an_owner_who_skips_the_reading_gets_an_app_that_keeps_only_the_latest_200(move: Move) -> None:
    """The others waited for Claude, and nothing needs them once the app runs."""
    for number in range(300):
        move.export.says(OWEN, OWEN, 1000 + number, "2026-12-25 10:00", f"word{number}.")
    move.save()
    move.run("list")
    move.owner_checks()
    move.run("fill")
    assert move.stored().count("word") == 300
    move.start()
    history = (move.data / f"chats/{OWEN}/history.jsonl").read_text()
    assert history.count("word") == 200 and "word299." in history


@pytest.mark.parametrize("problem", [DECLINED, OTHER])
def test_the_first_memory_stays_if_the_second_reading_fails(four: Move, problem: Ends) -> None:
    claude(four, FIRST)
    four.run("two")
    four.run("again", which=str(MIRA))
    assert "FIRST" in memory(four)
    claude(four, *[problem] * 9)
    said = four.run("rest")
    assert "could not be read" in said and "1 of them keep the memory that they had" in said
    assert asked(four.sdk.sides[2])["memory"] == ""  # It starts anew, and doesn't see the first one.
    assert "FIRST" in memory(four)


def test_nothing_of_an_earlier_reading_stays(four: Move) -> None:
    claude(four, FIRST, FIRST)
    four.run("two")
    four.run("again", which=f"{MIRA} {OWEN}")
    claude(four, SECOND)  # And in the other chat, it finds nothing now.
    four.run("rest")
    assert "SECOND" in memory(four) and memory(four, OWEN) == "" and "FIRST" not in four.stored()
    world = four.start()
    world.go("2026-12-26 21:01")
    assert "New in my memory" not in str(world.told)


def test_a_chat_that_claude_never_reads_doesnt_prevent_the_end(four: Move) -> None:
    four.run("two")
    claude(four, *[DECLINED] * 6)
    assert "2 chats could not be read" in four.run("rest")
    assert "REFUSED" not in four.run("finish", which="yes")


def test_the_new_raven_learns_by_itself_from_a_chat_that_claude_never_read(four: Move) -> None:
    four.sdk.learns_with = lambda side: DECLINED if "PRIVATE-D" in side.text else FIRST
    for step in ("two", "rest"):
        four.run(step)
    world = four.start(AGENT="on")
    world.agent.sdk.learns_with = lambda side: SECOND
    world.go("2026-12-26 20:01")
    world.wait(60)
    learned = [asked(side)["person"] for side in world.agent.sdk.sides]
    assert learned == ["Owen"] and "SECOND" in (world.agent.folder / "work/memory/owen-2002.md").read_text()
    world.agent.stop()


def test_a_stop_in_the_middle_reads_no_chat_twice(four: Move) -> None:
    claude(four, FIRST)
    four.run("two")
    claude(four, FIRST, KeyboardInterrupt())
    assert "Stopped" in four.run("rest")
    four.sdk.sides.clear()
    assert "4 of 4 chats are read" in four.run("rest")
    assert four.read == [2]


def test_a_stop_after_the_reading_of_a_chat_doesnt_read_only_its_latest_messages(
    move: Move, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The older messages go once the reading counts, and not before."""
    for number in range(500):
        move.export.says(OWEN, OWEN, 1000 + number, "2026-12-25 10:00", f"word{number}.")
    move.save()
    move.run("list")
    move.owner_checks()
    move.run("fill")
    filled = move.folder / "filled"
    shutil.copytree(move.data, filled)
    real, left = os.fsync, 0

    def fsync(file: int) -> None:
        nonlocal left
        left -= 1
        if left == 0:
            raise Stopped
        real(file)

    for nth in range(1, 200):
        shutil.rmtree(move.data)
        shutil.copytree(filled, move.data)
        left = nth
        try:
            with monkeypatch.context() as patch:
                patch.setattr(os, "fsync", fsync)
                move.run("two")
        except Stopped:
            move.run("two")
        else:
            break
        assert set(move.read) == {502, 3}, nth
        assert move.stored().count("word") == 200
    assert nth > 20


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


@pytest.mark.parametrize("which", ["", "Mira", "2099", "2001 2099"])
def test_only_a_chat_that_came_in_can_be_read_again(four: Move, which: str) -> None:
    four.run("two")
    before = four.stored()
    assert "REFUSED" in four.run("again", which=which) and four.stored() == before


def test_the_voice_comes_from_the_mac_with_the_first_reading(four: Move) -> None:
    four.run("two")
    assert (four.data / "shared/voice.md").read_text() == "VOICE-RULES\n"


def test_without_a_voice_nothing_is_read(four: Move) -> None:
    (four.me / "voice.md").unlink()
    assert "voice.md" in four.run("two") and four.sdk.sides == []


def test_nothing_of_the_reading_stays_outside_of_the_volume(four: Move, monkeypatch: pytest.MonkeyPatch) -> None:
    place = four.folder / "tmp"
    place.mkdir()
    monkeypatch.setattr("tempfile.tempdir", str(place))
    claude(four, FIRST, KeyboardInterrupt())
    assert "Stopped" in four.run("two")
    assert list(place.iterdir()) == []


def test_a_half_fill_is_never_read(four: Move, monkeypatch: pytest.MonkeyPatch) -> None:
    """Else some chats would be read without their older messages."""

    def stops(*_: object) -> None:
        raise KeyboardInterrupt

    four.run("two")
    with monkeypatch.context() as patch:
        patch.setattr("raven_import.volume.Volume.write_history", stops)
        assert "Stopped" in four.run("again", which="all")
    assert "REFUSED" in four.run("rest") and len(four.read) == 2
    assert "4 chats wait" in four.run("again", which="all")
    assert "4 of 4 chats are read" in four.run("rest")


def test_with_a_wrong_setting_nothing_is_read(four: Move) -> None:
    four.settings["CLAUDE_TOKEN"] = ""
    said = four.run("two")
    assert said.startswith("REFUSED") and "RAVEN_CLAUDE_API_KEY is missing" in said
    assert four.sdk.sides == []


def test_a_reading_leaves_as_many_messages_as_the_settings_say(four: Move) -> None:
    for nth in range(1, 60):
        four.export.says(MIRA, MIRA, 1000 + nth, "2026-12-25 12:00", f"word{nth}")
    four.settings["MESSAGES_KEPT"] = "30"
    four.start_again()
    four.fill()
    assert four.stored().count("word") == 30
