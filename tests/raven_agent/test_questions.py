"""Claude asks the owner something, and waits. The agent alone, over its real calls."""

from collections.abc import Iterator
from pathlib import Path

import pytest
from claude_agent_sdk import PermissionResultAllow, PermissionResultDeny

from raven_interface.events import Event, Question, QuestionOver, Reason
from raven_interface.work import Answer, NewConversation, new_id
from tests.raven.fake_sdk import Asks, asks
from tests.raven_agent.test_conversation import Talk, until, words

BEN = asks(("Which Ben?", ["From work", "Your cousin"]), then="Written.")


@pytest.fixture
def talk(tmp_path: Path) -> Iterator[Talk]:
    talk = Talk(tmp_path / "agent")
    yield talk
    if talk.agent.is_on:
        talk.agent.stop()


def questions(events: list[Event]) -> list[Question]:
    return [each for each in events if isinstance(each, Question)]


def test_a_question_of_claude_waits_for_its_answer_and_the_same_answer_goes_on(talk: Talk) -> None:
    talk.sdk.will(BEN)
    work = words("tell Ben I'm late")
    going, events = talk.begins(work)
    until(lambda: questions(events))
    [question] = questions(events)
    assert [(each.text, [c.label for c in each.choices], each.several) for each in question.questions] == [
        ("Which Ben?", ["From work", "Your cousin"], False)
    ]
    answer = Answer(event=question.id, answers={"Which Ben?": "From work"})
    assert talk.client.answer(work.id, answer)
    assert going.result(5).text == "Written." and len(talk.sdk.prompts) == 1
    [permission] = talk.sdk.permissions
    assert isinstance(permission, PermissionResultAllow)
    assert permission.updated_input == {**BEN.given, "answers": {"Which Ben?": "From work"}}
    assert talk.client.answer(work.id, answer)  # Again, because the bot didn't hear the first yes.


def test_no_other_tool_gets_a_yes(talk: Talk) -> None:
    talk.sdk.will(Asks("Bash", {"command": "made up"}))
    assert talk.says("one").text == "ok"
    [permission] = talk.sdk.permissions
    assert isinstance(permission, PermissionResultDeny) and permission.message


def test_after_a_restart_the_old_question_is_over_and_claude_can_ask_again(talk: Talk) -> None:
    talk.sdk.will(BEN, BEN)
    work = words("tell Ben I'm late")
    _, before = talk.begins(work)
    until(lambda: questions(before))
    talk.agent.stop()
    talk.agent.start()
    going, events = talk.begins(work)
    until(lambda: len(questions(events)) == 2)
    old, new = questions(events)
    assert old == questions(before)[0] and new.id != old.id
    assert [each.id for each in events if isinstance(each, QuestionOver)] == [old.id]
    assert not talk.client.answer(work.id, Answer(event=old.id, answers={"Which Ben?": "From work"}))
    assert "ask it again" in talk.sdk.prompts[-1]
    assert talk.client.answer(work.id, Answer(event=new.id, answers={"Which Ben?": "Your cousin"}))
    assert going.result(5).text == "Written."


@pytest.mark.parametrize("is_new", [False, True])
def test_a_stop_and_a_new_conversation_end_a_question(talk: Talk, is_new: bool) -> None:
    talk.sdk.will(BEN)
    work = words("tell Ben I'm late")
    going, events = talk.begins(work)
    until(lambda: talk.sdk.is_held and questions(events))
    if is_new:
        talk.begins(NewConversation(id=new_id()))
    else:
        talk.client.stop(work.id)
    assert going.result(5).why is Reason.STOPPED
    assert not talk.client.answer(work.id, Answer(event=questions(events)[0].id, answers={}))
