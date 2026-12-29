"""What the conversation has on the disk: whoever stops, on a full disk, and with the files of the version before, each piece of
work goes on, in the order of the owner, and once. `test_stops.py` stops both at each single moment."""

import json
from pathlib import Path
from typing import Any

import pytest

from raven.conversation import conversation
from raven.conversation.conversation import FAILED, FRESH
from tests.raven.agent.test_asking import one_write_fails
from tests.raven.fake_sdk import asks
from tests.raven.world import Stopped, World

MINUTE = 60
ID, LATER, OLD, EVENT = "0" * 32, "1" * 32, "2" * 32, "3" * 32


def asked_for(world: World) -> list[str]:
    """What Claude got, without what the app wrote above it."""
    return [each.split("\n")[-1] for each in world.agent.sdk.prompts]


def goes_on(world: World) -> None:
    for _ in range(3):
        world.wait(MINUTE)


def nothing_is_left(world: World) -> bool:
    state = json.loads((world.data / "agent/state.json").read_text())
    is_empty = not any(state[each] for each in ("asked", "over", "to_show", "dealt"))
    return is_empty and not [*(world.agent.folder / "jobs").iterdir()]


# --- a stop, and a full disk ---


def is_gone() -> None:
    raise Stopped


@pytest.mark.parametrize("before", [1, 2, 3])
def test_what_is_stored_is_done_after_a_stop_in_between(world: World, before: int) -> None:
    """The app stops after it has stored what the owner typed, and before the agent hears of it."""
    typed = ["one", "/clear", "two"]
    for text in typed[:before]:
        world.tell_bot(text)
    world.bot.parts.scheduler.start_due = is_gone  # type: ignore[method-assign]
    world.settle()
    assert len(json.loads((world.data / "agent/state.json").read_text())["asked"]) == before
    assert world.agent.sdk.prompts == []
    world.start()
    for text in typed[before:]:
        world.tell_bot(text)
    goes_on(world)
    [session] = world.agent.sdk.sessions.values()
    assert [each.split("\n")[-1] for each in session] == ["two"] and world.told.count(FRESH) == 1
    assert asked_for(world) in (["one", "two"], ["two"]) and nothing_is_left(world)


def test_on_a_full_disk_an_answer_waits_and_comes_once(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    twice = 0
    for nth in range(1, 40):
        world = World(tmp_path / str(nth)).ready()
        world.agent.hold()
        world.types("one")
        with monkeypatch.context() as patch:
            failed = one_write_fails(world, patch, nth)
            world.agent_goes_on()
            goes_on(world)
        assert asked_for(world) == ["one"] and "answer 1" in world.told, nth
        twice += world.told.count("answer 1") - 1  # Only if Telegram has it, and nobody could note that.
        assert nothing_is_left(world), nth
        world.agent.stop()
        if not failed:
            assert twice <= 1 and nth > 3  # The end, what is shown, and what the agent can forget.
            return
    pytest.fail("the disk was always full")


def test_a_bug_with_an_answer_ends_it_and_the_owner_hears_of_it(world: World, monkeypatch: pytest.MonkeyPatch) -> None:
    """Else the same end would come again after each start, with the same bug."""
    world.expects_bugs = True
    really = conversation._pieces

    def breaks(text: str) -> list[str]:
        if text == "answer 1":
            raise ValueError("made up")
        return really(text)

    monkeypatch.setattr(conversation, "_pieces", breaks)
    world.types("one")
    assert world.told[-1] == FAILED and len(world.events("work_failed")) == 1 and nothing_is_left(world)
    world.types("two")
    assert world.told[-1] == "answer 2" and asked_for(world) == ["one", "two"] and nothing_is_left(world)


# --- what the version before has stored. These are its files, letter for letter ---


def words(number: str, text: str, message: int, at: int, as_of: int = 0) -> dict[str, Any]:
    work = {"kind": "words", "id": number, "at": at, "text": text, "files": [], "card": None, "replied_to": ""}
    return {**in_line({**work, "news": []}, message), "as_of": as_of}


def in_line(work: dict[str, Any], message: int) -> dict[str, Any]:
    about = {"as_of": 0, "card": None, "quotes": False, "album": "", "not_before": 0}
    return {"work": work, "question": message, **about}


def state(**values: Any) -> dict[str, Any]:
    lists: dict[str, Any] = {
        name: [] for name in ("asked", "over", "to_show", "shown", "links", "dealt", "news", "changed", "reads", "made")
    }
    return {**lists, "last": 0, "try_at": 0, "told_away": False, "cards_told": {}, **values}


def stored_before(world: World, name: str, content: dict[str, Any]) -> None:
    """The app was updated: it starts on these files."""
    (world.data / f"agent/{name}.json").write_text(json.dumps(content))
    world.start()
    world.settle()


def test_the_words_of_the_version_before_are_stored_in_the_same_form(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("raven.conversation.conversation.new_id", lambda: ID)
    world.agent.hold()
    message = world.types("one")
    now = json.loads((world.data / "agent/state.json").read_text())
    its = words(ID, "one", message, int(world.now), as_of=now["asked"][0]["as_of"])
    assert now == state(asked=[its], last=message, shown=[message])


def test_all_that_waited_in_the_version_before_goes_on_after_the_update(world: World) -> None:
    now = int(world.now)
    waiting = [
        words(ID, "one", 9001, now),
        in_line({"kind": "new_conversation", "id": LATER}, 9002),
        words(OLD, "two", 9003, now),
    ]
    to_show = [{"text": "an answer from before", "question": 9000}]
    stored_before(world, "state", state(asked=waiting, last=9003, over=[EVENT], to_show=to_show, try_at=now + 60))
    assert world.told == [] and asked_for(world) == []  # Until the limit is over. The answer would only be cleared.
    world.telegram._id = 9003  # What comes later has a higher number.
    goes_on(world)
    assert asked_for(world) == ["one", "two"] and world.told == [FRESH, "answer 2"] and nothing_is_left(world)
    [session] = world.agent.sdk.sessions.values()
    assert [each.split("\n")[-1] for each in session] == ["two"]


def test_a_question_of_the_version_before_can_still_be_answered(world: World, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("raven.conversation.conversation.new_id", lambda: ID)
    world.agent.sdk.will(asks(("Which Ben?", ["From work", "Your cousin"]), then="Written."))
    message = world.types("tell ben i'm late")
    path = world.data / "agent/questions.json"
    [now] = json.loads(path.read_text())["waiting"]
    choices = [{"label": each, "description": f"about {each}"} for each in ("From work", "Your cousin")]
    waiting = {
        "id": now["id"],
        "work": ID,
        "reply_to": message,
        "questions": [{"text": "Which Ben?", "choices": choices, "several": False}],
        "answers": [],
        "shown": 1,
        "message": max(world.telegram.bot_chat),
        "chosen": [],
        "typed": [],
        "is_given": False,
        "is_ended": False,
        "is_changed": False,
    }
    before = {"waiting": [waiting], "closed": [], "last": 0}
    assert json.loads(path.read_text()) == before
    dealt = [{"work": ID, "event": now["id"], "answer": None}]
    its = words(ID, "tell ben i'm late", message, int(world.now))
    path.write_text(json.dumps(before))
    stored_before(world, "state", state(asked=[its], last=message, shown=[message], dealt=dealt))
    world.tap("Your cousin")
    world.agent_goes_on()
    goes_on(world)
    assert [each.updated_input["answers"] for each in world.agent.sdk.permissions] == [{"Which Ben?": "Your cousin"}]
    assert world.told[-1] == "Written." and asked_for(world) == ["tell ben i'm late"] and nothing_is_left(world)
