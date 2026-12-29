"""Someone edits or deletes a message, or a whole chat, and the conversation goes on. The old words leave the history, the
memory and the traces, whoever stops and whatever fails. What the agent does alone is in `tests/raven_agent/side_sessions/test_correct.py`.
"""

import json
from pathlib import Path
from typing import Any

import pytest

from tests.raven.agent.traces.test_traces import codes, reads
from tests.raven.cards import card
from tests.raven.crash import Crash
from tests.raven.fake_sdk import Call, Ends, Side
from tests.raven.harness import MIRA, OWEN, Harness

Json = dict[str, Any]
TEA = "- Likes tea (the person wrote it, 24 Dec 2026, 3)\n"


@pytest.fixture
def harness(harness: Harness) -> Harness:
    """With traces."""
    harness.settings = {"TRACES": "on"}
    harness.start()
    harness.settle()
    harness.claude.results = [{"kind": "no_reply"}] * 50
    return harness


def folder(harness: Harness) -> Path:
    return harness.agent.folder / "work/memory"


def path_of(harness: Harness, person: int) -> Path:
    return folder(harness) / f"{'mira' if person == MIRA else 'owen'}-{person}.md"


def knows(harness: Harness, body: Json, *people: int) -> None:
    """The memory of these people has what the message says."""
    for person in people:
        its = f"- HUSH (Mira wrote it, 24 Dec 2026, {body['message_id']})\n"
        path_of(harness, person).write_text(its + TEA)
        with (folder(harness) / "MEMORY.md").open("a") as index:
            index.write(f"- [{path_of(harness, person).stem}]({path_of(harness, person).name})\n")


@pytest.fixture
def body(harness: Harness) -> Json:
    """Mira wrote about her cat, and both know it."""
    harness.writes(MIRA, "hi")
    harness.writes(OWEN, "hey")
    body = harness.writes(MIRA, "my cat is HUSH")
    passes(harness)
    knows(harness, body, MIRA)
    return body


def corrects(harness: Harness, *answers: Any) -> None:
    for each in answers or ({"text": TEA},):
        harness.agent.sdk.side_will(each)


def passes(harness: Harness, seconds: int = 5) -> None:
    harness.settle()
    harness.wait(seconds)


def left(harness: Harness) -> str:
    """All that is on the disks of the two, but for the session file, the bot chat and MLflow."""
    folders = (harness.data, harness.agent.folder)
    return "\n".join(path.read_text() for each in folders for path in each.rglob("*") if path.is_file())


def corrections(harness: Harness) -> list[Side]:
    """The side sessions that corrected a file. All others prepare a card."""
    return [each for each in harness.agent.sdk.sides if "deleted" in json.loads(each.text)]


def sides(harness: Harness) -> int:
    return len(corrections(harness))


def cards(harness: Harness) -> int:
    return len(harness.agent.sdk.sides) - sides(harness)


@pytest.mark.parametrize("change", ["edit", "delete"])
def test_the_words_leave_the_history_and_the_memory(harness: Harness, body: Json, change: str) -> None:
    corrects(harness)
    harness.edits(body, "my cat is Waffle") if change == "edit" else harness.deletes(body)
    passes(harness)
    assert "HUSH" not in left(harness) and path_of(harness, MIRA).read_text() == TEA
    [side] = corrections(harness)
    asked, number = json.loads(side.text), body["message_id"]
    assert (asked["deleted"] == [number]) is (change == "delete") and "HUSH" in asked["file"]
    assert [each["text"] for each in asked["edited"]] == (["my cat is Waffle"] if change == "edit" else [])
    assert harness.events("memory_corrected") and "HUSH" not in "".join(harness.log)
    passes(harness, 3600)
    assert sides(harness) == 1 and list((harness.agent.folder / "jobs").iterdir()) == []


def test_no_draft_comes_before_the_memory_is_right(harness: Harness, body: Json) -> None:
    harness.agent.hold_sides()
    corrects(harness)

    before = cards(harness)
    harness.deletes(body)
    harness.settle()
    harness.now += 5
    harness.bot.step()
    assert sides(harness) == 1 and cards(harness) == before
    harness.agent.release_sides()
    harness.agent_goes_on()  # Until the correction has arrived.
    passes(harness)
    assert cards(harness) == before + 1


def test_a_card_about_the_message_is_void(harness: Harness, body: Json) -> None:
    harness.agent.sdk.will([reads(MIRA), card(harness, MIRA, "nice cat"), "It is there."])
    harness.types("tell mira it is nice")
    assert "Send" in harness.labels()
    corrects(harness)
    message, data = harness.button("Send")
    harness.deletes(body)
    harness.press(message, data)
    passes(harness)
    assert harness.got() == [] and "Send" not in harness.labels()


def test_a_message_that_is_older_than_the_history_is_corrected_too(harness: Harness, body: Json) -> None:
    harness.bot.parts.history._chats.remove(MIRA, {body["message_id"]})
    corrects(harness)
    harness.deletes(body)
    passes(harness)
    assert path_of(harness, MIRA).read_text() == TEA


# --- a whole chat ---


def test_a_deleted_chat_takes_its_history_its_memory_and_its_line_in_the_index_along(harness: Harness) -> None:
    first, body = harness.writes(MIRA, "hi"), harness.writes(MIRA, "HUSH")
    harness.writes(OWEN, "hey")
    number = harness.sends_file(MIRA, b"HUSH", "a.txt")
    harness.settle()
    knows(harness, body, MIRA, OWEN)
    assert (harness.agent.folder / f"files/{MIRA}").exists()
    corrects(harness)
    harness.deletes(first, body, number)
    passes(harness)
    assert "HUSH" not in left(harness)
    assert not path_of(harness, MIRA).exists() and path_of(harness, OWEN).read_text() == TEA
    for index in (folder(harness) / "MEMORY.md", harness.data / "history/index.json"):
        assert str(MIRA) not in index.read_text() and str(OWEN) in index.read_text()
    assert not (harness.data / f"history/{MIRA}.jsonl").exists()
    assert not [*(harness.agent.folder / f"files/{MIRA}").glob("*")]


def test_a_chat_that_is_deleted_while_the_agent_is_away_is_not_forgotten(harness: Harness, body: Json) -> None:
    others = [{**body, "message_id": body["message_id"] - each} for each in (1, 2)]
    harness.agent_stops()
    harness.deletes(body, *others)
    harness.settle()
    harness.start()
    passes(harness)
    assert path_of(harness, MIRA).exists()
    harness.agent.start()
    passes(harness, 10)
    assert not path_of(harness, MIRA).exists() and "HUSH" not in left(harness)


# --- what the conversation hears ---


def news(harness: Harness) -> list[str]:
    return [line for line in harness.agent.sdk.prompts[-1].split("\n") if " in chat " in line or "Chat " in line]


def test_the_conversation_hears_once_which_messages_no_longer_count(harness: Harness, body: Json) -> None:
    other = harness.writes(MIRA, "ZEBRA")
    harness.settle()
    harness.agent.sdk.will([reads(MIRA), "a"])
    harness.types("1")
    harness.edits(body, "LION")
    harness.edits(other, "TIGER")
    harness.deletes(body)
    passes(harness)
    harness.start()
    harness.types("2")
    deleted, edited = news(harness)
    assert deleted.startswith(f"[Deleted in chat {MIRA}: {body['message_id']}.")
    assert edited.startswith(f"[Edited in chat {MIRA}: {other['message_id']}.")
    assert not {"HUSH", "ZEBRA", "LION", "TIGER", "Mira"} & set(harness.agent.sdk.prompts[-1].replace(".", " ").split())
    harness.types("3")
    assert news(harness) == []


def test_it_hears_that_a_whole_chat_is_gone(harness: Harness) -> None:
    body = harness.writes(OWEN, "HUSH")
    harness.settle()
    harness.agent.sdk.will([reads(OWEN), "a"])
    harness.types("1")
    harness.deletes(body)
    passes(harness)
    harness.types("2")
    [line] = news(harness)
    assert line.startswith(f"[Chat {OWEN} was deleted.") and "Owen" not in line


# --- what an answer writes that goes on meanwhile ---


def test_after_an_answer_that_went_on_meanwhile_the_agent_looks_once_more(harness: Harness, body: Json) -> None:
    harness.agent.hold()
    harness.types("what does she say?")
    corrects(harness)
    harness.edits(body, "my cat is Waffle")
    passes(harness)
    assert path_of(harness, MIRA).read_text() == TEA
    knows(harness, body, OWEN)  # The answer has read the old words.
    corrects(harness)
    harness.start()
    harness.settle()
    assert sides(harness) == 1
    harness.agent_goes_on()
    passes(harness)
    assert sides(harness) == 2 and "HUSH" not in left(harness)
    passes(harness, 3600)
    assert sides(harness) == 2


# --- the traces ---


def test_the_traces_that_read_the_file_of_another_person_go_too(harness: Harness, body: Json) -> None:
    """Claude wrote what Mira said into the file of Owen, and a draft for Owen got that."""
    knows(harness, body, OWEN)
    harness.writes(OWEN, "and?")
    harness.settle()
    harness.wait(5)
    owen = codes(harness, OWEN)
    assert [each for each in harness.mlflow.traces if "HUSH" in repr(each) and each.chats == owen]
    corrects(harness, {"text": TEA}, {"text": TEA})
    harness.deletes(body)
    passes(harness)
    assert "HUSH" not in "".join(map(repr, harness.mlflow.traces))


def test_a_correction_leaves_no_trace(harness: Harness, body: Json) -> None:
    corrects(harness)
    harness.deletes(body)
    passes(harness)
    assert sides(harness) == 1 and "HUSH" not in "".join(map(repr, harness.mlflow.traces))


def only_mira_has_news(harness: Harness, body: Json) -> None:
    state = harness.data / f"chats/{OWEN}/state.json"
    state.write_text(json.dumps({**json.loads(state.read_text()), "learned": body["message_id"]}))
    harness.start()


def learnings(harness: Harness) -> int:
    return sum("learn_after" in each.text for each in harness.agent.sdk.sides)


def test_a_learning_that_began_before_brings_no_old_words_back(harness: Harness, body: Json) -> None:
    """It had the old message and the old memory, and its answer has the words again."""
    only_mira_has_news(harness, body)
    again = f"- HUSH (Mira wrote it, 24 Dec 2026, {body['message_id']})\n{TEA}"
    corrects(harness, {"memory": f"{again}- HUSH is a cat (the person wrote it, 26 Dec 2026, 9)\n", "gone": []})
    harness.agent.hold_sides()
    harness.go("2026-12-26 20:00")
    harness.wait(1)
    assert learnings(harness) == 1 and "HUSH" in harness.agent.sdk.sides[-1].text
    harness.agent.sdk.holds_sides = False  # Those that come now go on. The learning still waits.
    corrects(harness)
    harness.deletes(body)
    passes(harness)
    assert path_of(harness, MIRA).read_text() == TEA
    corrects(harness, {"memory": TEA, "gone": []})
    harness.sides_go_on()
    harness.settle()
    passes(harness)
    passes(harness)
    assert path_of(harness, MIRA).read_text() == TEA and "HUSH" not in left(harness)
    assert learnings(harness) == 2
    assert "HUSH" not in "".join(map(repr, harness.mlflow.traces))


def test_a_learning_between_the_deletion_and_the_correction_keeps_no_trace(harness: Harness, body: Json) -> None:
    """It began after the deletion, so only the correction knows that it read the old words."""
    only_mira_has_news(harness, body)
    old = path_of(harness, MIRA).read_text()
    harness.go("2026-12-26 19:59")
    harness.deletes(body)
    corrects(harness, RuntimeError("PRIVATE"), {"memory": old, "gone": []}, {"text": TEA})
    passes(harness, 30)
    harness.go("2026-12-26 20:00")
    harness.wait(1)
    assert learnings(harness) == 1 and "HUSH" in "".join(map(repr, harness.mlflow.traces))
    passes(harness, 60)
    assert sides(harness) == 2 and "HUSH" not in left(harness) + "".join(map(repr, harness.mlflow.traces))


# --- when something fails ---


@pytest.mark.parametrize(
    ("does", "tries"),
    [
        ([RuntimeError("PRIVATE")] * 9, 3),  # Then the program does it alone.
        ([*[Ends({"is_error": True, "api_error_status": 429})] * 5, {"text": TEA}], 6),  # The limit of the plan.
    ],
)
def test_it_is_tried_again_until_it_works_also_after_a_restart(
    harness: Harness, body: Json, does: list[Any], tries: int
) -> None:
    corrects(harness, *does)
    harness.deletes(body)
    passes(harness)
    for _ in range(tries + 1):
        harness.start()
        passes(harness, 5 * 60)
    assert path_of(harness, MIRA).read_text() == TEA and sides(harness) == tries
    assert "PRIVATE" not in left(harness) + "".join(harness.log)


def test_a_stop_of_the_bot_at_any_write_loses_no_deletion_of_a_chat(
    harness: Harness, monkeypatch: pytest.MonkeyPatch
) -> None:
    """`agent/test_stops.py` has the deletion of one message."""
    for nth in range(1, 60):
        first, body = harness.writes(MIRA, "hi"), harness.writes(MIRA, "HUSH")
        harness.writes(OWEN, "hey")
        passes(harness)
        harness.types("/clear")
        harness.agent.sdk.will([reads(MIRA), Call("Read", {"file_path": f"/raven/work/memory/owen-{OWEN}.md"}), "HUSH"])
        harness.types("1")
        for path in folder(harness).glob("*-*.md"):
            path.unlink()
        knows(harness, body, MIRA, OWEN)
        harness.agent.sdk.side_results = [[{"text": TEA}] for _ in range(9)]
        with monkeypatch.context() as patch:
            stop = Crash(harness, patch)
            stop.at_write(nth, after=False)
            harness.deletes(body, first)
            passes(harness)
            stop.restart()
            passes(harness, 10)
        assert "HUSH" not in left(harness), nth
        assert "HUSH" not in "".join(map(repr, harness.mlflow.traces)), nth
        assert not path_of(harness, MIRA).exists(), nth
        harness.types("2")
        assert f"Chat {MIRA} was deleted" in harness.agent.sdk.prompts[-1], nth
        if not stop.happened:
            assert nth > 5
            return
    pytest.fail("it always stopped")
