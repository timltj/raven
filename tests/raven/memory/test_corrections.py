"""Someone edits or deletes a message, or a whole chat, and the conversation goes on. The old words leave the history, the
memory and the traces, whoever stops and whatever fails. What the agent does alone is in `tests/raven_agent/side/test_correct.py`.
"""

import json
from pathlib import Path
from typing import Any

import pytest

from raven.core.events import Why
from raven_interface.sources import names
from tests.raven.agent.traces.test_traces import codes, reads
from tests.raven.cards import card
from tests.raven.fake_sdk import Call, Ends, Side
from tests.raven.stop import Stop
from tests.raven.world import MIRA, OWEN, World

Json = dict[str, Any]
TEA = "- Likes tea (the person wrote it, 24 Dec 2026, 3)\n"


@pytest.fixture
def world(world: World) -> World:
    """With traces."""
    world.settings = {"TRACES": "on"}
    world.start()
    world.settle()
    world.claude.results = [{"kind": "no_reply"}] * 50
    return world


def folder(world: World) -> Path:
    return world.agent.folder / "work/memory"


def path_of(world: World, person: int) -> Path:
    return folder(world) / f"{'mira' if person == MIRA else 'owen'}-{person}.md"


def knows(world: World, body: Json, *people: int) -> None:
    """The memory of these people has what the message says."""
    for person in people:
        its = f"- HUSH (Mira wrote it, 24 Dec 2026, {body['message_id']})\n"
        path_of(world, person).write_text(its + TEA)
        with (folder(world) / "MEMORY.md").open("a") as index:
            index.write(f"- [{path_of(world, person).stem}]({path_of(world, person).name})\n")


@pytest.fixture
def body(world: World) -> Json:
    """Mira wrote about her cat, and both know it."""
    world.writes(MIRA, "hi")
    world.writes(OWEN, "hey")
    body = world.writes(MIRA, "my cat is HUSH")
    passes(world)
    knows(world, body, MIRA)
    return body


def corrects(world: World, *answers: Any) -> None:
    for each in answers or ({"text": TEA},):
        world.agent.sdk.side_will(each)


def passes(world: World, seconds: int = 5) -> None:
    world.settle()
    world.wait(seconds)


def left(world: World) -> str:
    """All that is on the disks of the two, but for the session file, the bot chat and MLflow."""
    folders = (world.data, world.agent.folder)
    return "\n".join(path.read_text() for each in folders for path in each.rglob("*") if path.is_file())


def corrections(world: World) -> list[Side]:
    """The side sessions that corrected a file. All others prepare a card."""
    return [each for each in world.agent.sdk.sides if "deleted" in json.loads(each.text)]


def sides(world: World) -> int:
    return len(corrections(world))


def cards(world: World) -> int:
    return len(world.agent.sdk.sides) - sides(world)


@pytest.mark.parametrize("change", ["edit", "delete"])
def test_the_words_leave_the_history_and_the_memory(world: World, body: Json, change: str) -> None:
    corrects(world)
    world.edits(body, "my cat is Waffle") if change == "edit" else world.deletes(body)
    passes(world)
    assert "HUSH" not in left(world) and path_of(world, MIRA).read_text() == TEA
    [side] = corrections(world)
    asked, number = json.loads(side.text), body["message_id"]
    assert (asked["deleted"] == [number]) is (change == "delete") and "HUSH" in asked["file"]
    assert [each["text"] for each in asked["edited"]] == (["my cat is Waffle"] if change == "edit" else [])
    assert world.events("memory_corrected") and "HUSH" not in "".join(world.log)
    passes(world, 3600)
    assert sides(world) == 1 and list((world.agent.folder / "jobs").iterdir()) == []


def test_no_draft_comes_before_the_memory_is_right(world: World, body: Json) -> None:
    world.agent.hold_sides()
    corrects(world)

    before = cards(world)
    world.deletes(body)
    world.settle()
    world.now += 5
    world.bot.step()
    assert sides(world) == 1 and cards(world) == before
    world.agent.release_sides()
    passes(world)
    assert cards(world) == before + 1


@pytest.mark.parametrize("change", ["edit", "delete"])
def test_a_card_about_the_message_is_void(world: World, body: Json, change: str) -> None:
    world.agent.sdk.will([reads(MIRA), card(world, MIRA, "nice cat"), "It is there."])
    world.types("tell mira it is nice")
    assert "Send" in world.labels()
    corrects(world)
    message, data = world.button("Send")
    world.edits(body, "x") if change == "edit" else world.deletes(body)
    world.press(message, data)
    passes(world)
    assert world.got() == [] and "Send" not in world.labels()


def test_a_message_that_is_older_than_the_history_is_corrected_too(world: World, body: Json) -> None:
    world.bot.parts.history._chats.remove(MIRA, {body["message_id"]})
    corrects(world)
    world.deletes(body)
    passes(world)
    assert path_of(world, MIRA).read_text() == TEA


# --- a whole chat ---


def test_a_deleted_chat_takes_its_history_its_memory_and_its_line_in_the_index_along(world: World) -> None:
    first, body = world.writes(MIRA, "hi"), world.writes(MIRA, "HUSH")
    world.writes(OWEN, "hey")
    number = world.sends_file(MIRA, b"HUSH", "a.txt")
    world.settle()
    knows(world, body, MIRA, OWEN)
    assert (world.agent.folder / f"files/{MIRA}").exists()
    corrects(world)
    world.deletes(first, body, number)
    passes(world)
    assert "HUSH" not in left(world)
    assert not path_of(world, MIRA).exists() and path_of(world, OWEN).read_text() == TEA
    for index in (folder(world) / "MEMORY.md", world.data / "history/index.json"):
        assert str(MIRA) not in index.read_text() and str(OWEN) in index.read_text()
    assert not (world.data / f"history/{MIRA}.jsonl").exists()
    assert not [*(world.agent.folder / f"files/{MIRA}").glob("*")]


def test_a_chat_that_is_deleted_while_the_agent_is_away_is_not_forgotten(world: World, body: Json) -> None:
    others = [{**body, "message_id": body["message_id"] - each} for each in (1, 2)]
    world.agent_stops()
    world.deletes(body, *others)
    world.settle()
    world.start()
    passes(world)
    assert path_of(world, MIRA).exists()
    world.agent.start()
    passes(world, 10)
    assert not path_of(world, MIRA).exists() and "HUSH" not in left(world)


# --- what the conversation hears ---


def news(world: World) -> list[str]:
    return [line for line in world.agent.sdk.prompts[-1].split("\n") if " in chat " in line or "Chat " in line]


def test_the_conversation_hears_once_which_messages_no_longer_count(world: World, body: Json) -> None:
    other = world.writes(MIRA, "ZEBRA")
    world.settle()
    world.agent.sdk.will([reads(MIRA), "a"])
    world.types("1")
    world.edits(body, "LION")
    world.edits(other, "TIGER")
    world.deletes(body)
    passes(world)
    world.start()
    world.types("2")
    deleted, edited = news(world)
    assert deleted.startswith(f"[Deleted in chat {MIRA}: {body['message_id']}.")
    assert edited.startswith(f"[Edited in chat {MIRA}: {other['message_id']}.")
    assert not {"HUSH", "ZEBRA", "LION", "TIGER", "Mira"} & set(world.agent.sdk.prompts[-1].replace(".", " ").split())
    world.types("3")
    assert news(world) == []


def test_it_hears_nothing_of_a_chat_that_it_never_read_and_nothing_after_new(world: World, body: Json) -> None:
    world.agent.sdk.will([reads(OWEN), "a"])
    world.types("1")
    world.edits(body, "LION")
    passes(world)
    world.types("2")
    assert news(world) == []
    world.agent.sdk.will([reads(MIRA), "a"])
    world.types("3")
    world.deletes(body)
    passes(world)
    world.types("/clear")
    world.types("4")
    assert news(world) == []


def test_it_hears_that_a_whole_chat_is_gone(world: World) -> None:
    body = world.writes(OWEN, "HUSH")
    world.settle()
    world.agent.sdk.will([reads(OWEN), "a"])
    world.types("1")
    world.deletes(body)
    passes(world)
    world.types("2")
    [line] = news(world)
    assert line.startswith(f"[Chat {OWEN} was deleted.") and "Owen" not in line


# --- what an answer writes that goes on meanwhile ---


def test_after_an_answer_that_went_on_meanwhile_the_agent_looks_once_more(world: World, body: Json) -> None:
    world.agent.hold()
    world.types("what does she say?")
    corrects(world)
    world.edits(body, "my cat is Waffle")
    passes(world)
    assert path_of(world, MIRA).read_text() == TEA
    knows(world, body, OWEN)  # The answer has read the old words.
    corrects(world)
    world.start()
    world.settle()
    assert sides(world) == 1
    world.agent_goes_on()
    passes(world)
    assert sides(world) == 2 and "HUSH" not in left(world)
    passes(world, 3600)
    assert sides(world) == 2


# --- the traces ---


def test_the_traces_that_read_the_file_of_another_person_go_too(world: World, body: Json) -> None:
    """Claude wrote what Mira said into the file of Owen, and a draft for Owen got that."""
    knows(world, body, OWEN)
    world.writes(OWEN, "and?")
    world.settle()
    world.wait(5)
    owen = codes(world, OWEN)
    assert [each for each in world.mlflow.traces if "HUSH" in repr(each) and each.chats == owen]
    corrects(world, {"text": TEA}, {"text": TEA})
    world.deletes(body)
    passes(world)
    assert "HUSH" not in "".join(map(repr, world.mlflow.traces))


def test_a_correction_leaves_no_trace(world: World, body: Json) -> None:
    corrects(world)
    world.deletes(body)
    passes(world)
    assert sides(world) == 1 and "HUSH" not in "".join(map(repr, world.mlflow.traces))


def only_mira_has_news(world: World, body: Json) -> None:
    state = world.data / f"chats/{OWEN}/state.json"
    state.write_text(json.dumps({**json.loads(state.read_text()), "learned": body["message_id"]}))
    world.start()


def learnings(world: World) -> int:
    return sum("learn_after" in each.text for each in world.agent.sdk.sides)


@pytest.mark.parametrize("ends", ["before the deletion is corrected", "after it"])
def test_a_learning_that_began_before_brings_no_old_words_back(world: World, body: Json, ends: str) -> None:
    """It had the old message and the old memory, and its answer has the words again."""
    only_mira_has_news(world, body)
    again = f"- HUSH (Mira wrote it, 24 Dec 2026, {body['message_id']})\n{TEA}"
    corrects(world, {"memory": f"{again}- HUSH is a cat (the person wrote it, 26 Dec 2026, 9)\n", "gone": []})
    world.agent.hold_sides()
    world.go("2026-12-26 20:00")
    world.wait(1)
    assert learnings(world) == 1 and "HUSH" in world.agent.sdk.sides[-1].text
    world.agent.sdk.holds_sides = False  # Those that come now go on. The learning still waits.
    if ends == "after it":
        corrects(world)
        world.deletes(body)
        passes(world)
        assert path_of(world, MIRA).read_text() == TEA
        corrects(world, {"memory": TEA, "gone": []})
        world.sides_go_on()
    else:
        world.deletes(body)
        world.settle()
        corrects(world, {"memory": again, "gone": []}, {"text": TEA})  # The memory still has them then.
        world.sides_go_on()
    world.settle()
    passes(world)
    passes(world)
    assert path_of(world, MIRA).read_text() == TEA and "HUSH" not in left(world)
    assert learnings(world) == 2
    assert "HUSH" not in "".join(map(repr, world.mlflow.traces))


def test_a_learning_between_the_deletion_and_the_correction_keeps_no_trace(world: World, body: Json) -> None:
    """It began after the deletion, so only the correction knows that it read the old words."""
    only_mira_has_news(world, body)
    old = path_of(world, MIRA).read_text()
    world.go("2026-12-26 19:59")
    world.deletes(body)
    corrects(world, RuntimeError("PRIVATE"), {"memory": old, "gone": []}, {"text": TEA})
    passes(world, 30)
    world.go("2026-12-26 20:00")
    world.wait(1)
    assert learnings(world) == 1 and "HUSH" in "".join(map(repr, world.mlflow.traces))
    passes(world, 60)
    assert sides(world) == 2 and "HUSH" not in left(world) + "".join(map(repr, world.mlflow.traces))


# --- when something fails ---


@pytest.mark.parametrize(
    ("does", "tries"),
    [
        ([RuntimeError("PRIVATE")] * 9, 3),  # Then the program does it alone.
        ([Ends({"stop_reason": "refusal"})] * 9, 3),
        ([*[Ends({"is_error": True, "api_error_status": 429})] * 5, {"text": TEA}], 6),  # The limit of the plan.
    ],
)
def test_it_is_tried_again_until_it_works_also_after_a_restart(
    world: World, body: Json, does: list[Any], tries: int
) -> None:
    corrects(world, *does)
    world.deletes(body)
    passes(world)
    for _ in range(tries + 1):
        world.start()
        passes(world, 5 * 60)
    assert path_of(world, MIRA).read_text() == TEA and sides(world) == tries
    assert "PRIVATE" not in left(world) + "".join(world.log)


def test_a_refused_model_waits_for_another_one(world: World, body: Json) -> None:
    corrects(world, Ends({"is_error": True, "api_error_status": 404}), {"text": TEA})
    world.deletes(body)
    passes(world)
    assert world.bot.parts.health.problem is Why.MODEL_REFUSED
    passes(world, 5 * 60)
    assert world.bot.parts.health.problem is None and path_of(world, MIRA).read_text() == TEA


def test_an_agent_that_stops_in_the_middle_does_it_after_its_start(world: World, body: Json) -> None:
    world.agent.hold_sides()
    corrects(world)
    world.deletes(body)
    world.settle()
    world.now += 5
    world.bot.step()
    world.agent_stops()
    passes(world)
    assert "HUSH" in path_of(world, MIRA).read_text()
    world.agent.sdk.holds_sides = False
    corrects(world)
    world.agent.start()
    passes(world, 10)
    assert "HUSH" not in left(world)


@pytest.mark.parametrize("after", [False, True])
@pytest.mark.parametrize("what", ["edit", "delete", "chat"])
def test_a_stop_of_the_bot_at_any_write_loses_nothing(
    world: World, monkeypatch: pytest.MonkeyPatch, what: str, after: bool
) -> None:
    for nth in range(1, 60):
        first, body = world.writes(MIRA, "hi"), world.writes(MIRA, "HUSH")
        world.writes(OWEN, "hey")
        passes(world)
        world.types("/clear")
        world.agent.sdk.will([reads(MIRA), Call("Read", {"file_path": f"/raven/work/memory/owen-{OWEN}.md"}), "HUSH"])
        world.types("1")
        for path in folder(world).glob("*-*.md"):
            path.unlink()
        knows(world, body, MIRA, OWEN)
        world.agent.sdk.side_results = [[{"text": TEA}] for _ in range(9)]
        with monkeypatch.context() as patch:
            stop = Stop(world, patch)
            stop.at_write(nth, after)
            if what == "edit":
                world.edits(body, "LION")
            else:
                world.deletes(body, *([first] if what == "chat" else []))
            passes(world)
            stop.restart()
            passes(world, 10)
        assert "HUSH" not in left(world), nth
        assert "HUSH" not in "".join(map(repr, world.mlflow.traces)), nth
        assert path_of(world, MIRA).exists() is (what != "chat"), nth
        world.types("2")
        prompt = world.agent.sdk.prompts[-1]
        assert names(prompt, {body["message_id"]}) or f"Chat {MIRA} was deleted" in prompt, nth
        if not stop.happened:
            assert nth > 5
            return
        world.deletes(first, body)
        passes(world)
        passes(world)
    pytest.fail("it always stopped")
