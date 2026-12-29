"""What the conversation has on the disk, after a bug and with the files of the version before: each piece of work goes on, in
the order of the owner, and once. `test_stops.py` stops the bot and the agent."""

import json
from typing import Any

import pytest

from raven.conversation import conversation
from raven.conversation.conversation import FAILED, FRESH
from tests.raven.fake_sdk import asks
from tests.raven.harness import Harness

MINUTE = 60
ID, LATER, OLD, EVENT = "0" * 32, "1" * 32, "2" * 32, "3" * 32


def asked_for(harness: Harness) -> list[str]:
    """What Claude got, without what the app wrote above it."""
    return [each.split("\n")[-1] for each in harness.agent.sdk.prompts]


def goes_on(harness: Harness) -> None:
    for _ in range(3):
        harness.wait(MINUTE)


def nothing_is_left(harness: Harness) -> bool:
    state = json.loads((harness.data / "agent/state.json").read_text())
    is_empty = not any(state[each] for each in ("asked", "over", "to_show", "dealt"))
    return is_empty and not [*(harness.agent.folder / "jobs").iterdir()]


def test_a_bug_with_an_answer_ends_it_and_the_owner_hears_of_it(
    harness: Harness, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Else the same end would come again after each start, with the same bug."""
    harness.expects_bugs = True
    really = conversation._pieces

    def breaks(text: str) -> list[str]:
        if text == "answer 1":
            raise ValueError("made up")
        return really(text)

    monkeypatch.setattr(conversation, "_pieces", breaks)
    harness.types("one")
    assert harness.told[-1] == FAILED and len(harness.events("work_failed")) == 1 and nothing_is_left(harness)
    harness.types("two")
    assert harness.told[-1] == "answer 2" and asked_for(harness) == ["one", "two"] and nothing_is_left(harness)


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


def stored_before(harness: Harness, name: str, content: dict[str, Any]) -> None:
    """The app was updated: it starts on these files."""
    (harness.data / f"agent/{name}.json").write_text(json.dumps(content))
    harness.start()
    harness.settle()


def test_all_that_waited_in_the_version_before_goes_on_after_the_update(harness: Harness) -> None:
    now = int(harness.now)
    waiting = [
        words(ID, "one", 9001, now),
        in_line({"kind": "new_conversation", "id": LATER}, 9002),
        words(OLD, "two", 9003, now),
    ]
    to_show = [{"text": "an answer from before", "question": 9000}]
    stored_before(harness, "state", state(asked=waiting, last=9003, over=[EVENT], to_show=to_show, try_at=now + 60))
    assert harness.told == [] and asked_for(harness) == []  # Until the limit is over. The answer would only be cleared.
    harness.telegram._id = 9003  # What comes later has a higher number.
    goes_on(harness)
    assert asked_for(harness) == ["one", "two"] and harness.told == [FRESH, "answer 2"] and nothing_is_left(harness)
    [session] = harness.agent.sdk.sessions.values()
    assert [each.split("\n")[-1] for each in session] == ["two"]


def test_a_question_of_the_version_before_can_still_be_answered(
    harness: Harness, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("raven.conversation.conversation.new_id", lambda: ID)
    harness.agent.sdk.will(asks(("Which Ben?", ["From work", "Your cousin"]), then="Written."))
    message = harness.types("tell ben i'm late")
    path = harness.data / "agent/questions.json"
    [now] = json.loads(path.read_text())["waiting"]
    choices = [{"label": each, "description": f"about {each}"} for each in ("From work", "Your cousin")]
    waiting = {
        "id": now["id"],
        "work": ID,
        "reply_to": message,
        "questions": [{"text": "Which Ben?", "choices": choices, "several": False}],
        "answers": [],
        "shown": 1,
        "message": max(harness.telegram.bot_chat),
        "chosen": [],
        "typed": [],
        "is_given": False,
        "is_ended": False,
        "is_changed": False,
    }
    before = {"waiting": [waiting], "closed": [], "last": 0}
    assert json.loads(path.read_text()) == before
    dealt = [{"work": ID, "event": now["id"], "answer": None}]
    its = words(ID, "tell ben i'm late", message, int(harness.now))
    path.write_text(json.dumps(before))
    stored_before(harness, "state", state(asked=[its], last=message, shown=[message], dealt=dealt))
    harness.tap("Your cousin")
    harness.agent_goes_on()
    goes_on(harness)
    assert [each.updated_input["answers"] for each in harness.agent.sdk.permissions] == [{"Which Ben?": "Your cousin"}]
    assert harness.told[-1] == "Written." and asked_for(harness) == ["tell ben i'm late"] and nothing_is_left(harness)
