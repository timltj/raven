"""Each answer of the agent is one trace, whoever stops and whatever fails, and it follows the rule for what is forgotten."""

import json
from typing import Any

import pytest

from raven.agent.traces.trace import Trace
from tests.raven.cards import card
from tests.raven.fake_sdk import Call, Dies, Uses, asks
from tests.raven.world import MIRA, OWEN, World


@pytest.fixture
def world(world: World) -> World:
    """With traces."""
    world.settings = {"TRACES": "on"}
    world.start()
    world.settle()
    return world


def reads(person: int, tool: str = "Read") -> Call:
    return Call(tool, {"file_path" if tool == "Read" else "path": f"/chats/{person}.jsonl"})


def answers(world: World) -> list[Trace]:
    """The traces that are in MLflow now."""
    return [each for each in world.mlflow.traces if each.kind == "conversation"]


def test_an_answer_is_one_trace_with_its_steps_its_own_cost_and_its_line_in_the_log(world: World) -> None:
    world.types("one")
    world.agent.sdk.will([Call("WebSearch", {"query": "lakes"}, "a lake"), "Go to the lake."])
    world.types("where to?")
    first, second = answers(world)
    assert [each.name for each in second.steps] == ["Claude", "Claude", "WebSearch", "Claude", "Claude"]
    search = second.steps[2]
    assert (search.given, search.result, search.failed) == ({"query": "lakes"}, "a lake", False)
    assert "Hm." in str(second.steps[0].result) and second.instructions == "RULES"
    assert second.began <= search.began <= search.ended <= second.ended and first.ended <= second.began
    assert (second.about, second.answer, second.why) == ("where to?", "Go to the lake.", "")
    assert "where to?" in str(second.request) and "one" not in str(second.request)
    assert first.cost == second.cost == pytest.approx(0.01)  # The SDK adds them up.
    assert (second.model, second.effort) == ("made up", "medium") and first.session == second.session
    lines = world.events("agent_answered")
    assert [f"run={each.run} " in line for each, line in zip((first, second), lines, strict=True)] == [True, True]


def test_what_a_subagent_did_is_within_its_step(world: World) -> None:
    world.agent.sdk.will(
        [Call("Agent", {"prompt": "look"}, "found"), Call("WebSearch", {"query": "x"}, "y", within=0), "ok"]
    )
    world.types("look for it")
    [trace] = answers(world)
    names = {each.id: each.name for each in trace.steps}
    [search] = [each for each in trace.steps if each.name == "WebSearch"]
    assert names[search.within] == "Agent"
    [agent] = [each for each in trace.steps if each.name == "Agent"]
    assert agent.began <= search.began <= search.ended <= agent.ended  # Its result came before that.


@pytest.mark.parametrize(
    ("result", "why"),
    [
        ({"is_error": True, "api_error_status": 429}, "plan_limit"),
        ({"stop_reason": "refusal"}, "declined"),
        ({"is_error": True}, "unusable"),
    ],
)
def test_an_answer_that_failed_is_a_trace_with_the_reason(world: World, result: dict[str, Any], why: str) -> None:
    world.agent.sdk.will(result)
    world.types("one")
    [trace] = answers(world)
    assert trace.why == why and trace.steps


def test_an_engine_that_ends_twice_leaves_one_trace(world: World) -> None:
    world.agent.sdk.will(Dies(), Dies())
    world.types("one")
    [trace] = answers(world)
    assert trace.why == "unusable" and trace.chats == ("all",)  # Nobody knows what the first try read.


def test_one_answer_to_two_questions_is_one_trace(world: World) -> None:
    world.agent.sdk.takes_in = True
    world.agent.hold()
    world.types("one")
    world.types("two")
    world.agent_goes_on()
    world.settle()
    [trace] = answers(world)
    assert "one" in str(trace.request) and "two" in str(trace.request)


def test_a_restart_of_the_bot_in_the_middle_leaves_one_trace(world: World) -> None:
    world.agent.hold()
    world.types("one")
    world.start()
    world.settle()
    world.agent_goes_on()
    world.settle()
    assert len(answers(world)) == 1


@pytest.mark.parametrize("how", ["away", "off"])
def test_without_mlflow_raven_works_the_same(world: World, how: str) -> None:
    world.mlflow.is_on = False
    if how == "off":
        world.settings = {"TRACES": "off"}
        world.start()
    world.types("one")
    assert "answer 1" in world.told and world.mlflow.traces == []


def test_half_an_emoji_in_a_result_loses_no_answer_and_no_trace(world: World) -> None:
    world.agent.sdk.will([Call("WebSearch", {"query": "x"}, "cut \ud83d"), "ok"])
    world.types("one")
    assert "ok" in world.told and len(answers(world)) == 1


def test_what_became_of_a_draft_is_on_its_trace(world: World) -> None:
    world.draft()
    world.tap("Send")
    assert world.mlflow.became == ["sent"]


def test_a_card_and_a_question_are_steps_that_read_no_chat(world: World, messages: Any) -> None:
    world.agent.sdk.will([reads(MIRA), card(world, MIRA, "sure"), "It is there."], asks(("Which Ben?", ["Work"])))
    world.types("1")
    world.types("2")
    world.tap("Work")
    world.agent_goes_on()
    world.settle()
    first, second = answers(world)
    [shows] = [each for each in first.steps if each.name == "mcp__raven__card"]
    [asked] = [each for each in second.steps if each.name == "AskUserQuestion"]
    assert "Nothing was sent" in str(shows.result) and asked.result
    assert first.chats == second.chats == codes(world, MIRA)


def test_what_became_of_a_card_of_the_conversation_is_on_the_trace_of_its_answer(world: World, messages: Any) -> None:
    world.agent.sdk.will([card(world, MIRA, "sure"), "It is there."])
    world.types("tell mira yes")
    world.tap("Send")
    [trace] = answers(world)
    assert world.mlflow.feedback[trace.run][0] == "sent"


# --- what must not be in one ---


@pytest.mark.parametrize(
    "call",
    [
        Call("Bash", {"command": "cat plan.txt"}),
        Call("Bash", {"command": "cat plan.txt"}, failed=True),
        Call("Read", {"file_path": "/raven/files/plan.txt"}),
        Call("Read", {"file_path": "/chats/../raven/files/plan.txt"}),
        Call("Grep", {"pattern": "x"}),
        Call("A tool that is new", {}),
    ],
)
def test_what_can_be_from_an_attachment_is_there_only_with_its_size(world: World, call: Call) -> None:
    world.agent.sdk.will([call, "ok"])
    world.types("what is in it?")
    [trace] = answers(world)
    assert "PRIVATE" not in str(trace) and "'bytes': 7" in str(trace)


def test_a_chat_is_quoted_and_a_picture_never(world: World) -> None:
    picture = [{"type": "image", "source": {"media_type": "image/png", "data": "PICTURE="}}]
    world.agent.sdk.will([reads(MIRA), Call("Read", {"file_path": "/chats/x.png"}, picture), "ok"])
    world.types("and?")
    assert "PRIVATE" in str(answers(world)) and "PICTURE" not in str(answers(world))


# --- what is forgotten ---


@pytest.fixture
def messages(world: World) -> dict[int, Any]:
    found = {person: world.writes(person, "ZEBRA") for person in (MIRA, OWEN)}
    world.settle()
    return found


def codes(world: World, *chats: int) -> tuple[str, ...]:
    return tuple(sorted(world.bot.log.code_of(chat) for chat in chats))


def test_a_trace_names_each_chat_that_the_conversation_read_until_new(world: World, messages: Any) -> None:
    index = Call("Read", {"file_path": "/chats/index.json"})
    world.agent.sdk.will([index, "a"], [reads(MIRA), "b"], [reads(OWEN, "Grep"), "c"], "d", [Call("Bash", {}), "e"])
    for text in ("1", "2", "3", "4", "5", "/clear", "6"):
        world.types(text)
    both = codes(world, MIRA, OWEN)
    assert [each.chats for each in answers(world)] == [(), codes(world, MIRA), both, both, ("all",), ()]


def test_an_attachment_counts_for_its_chat_and_is_never_quoted(world: World, messages: Any) -> None:
    number = world.sends_file(OWEN, b"PRIVATE", "a.txt")["message_id"]
    world.settle()
    world.agent.sdk.will(
        [Uses("get_file", lambda: {"chat": OWEN, "number": number}), "a"],
        [Call("Read", {"file_path": f"/raven/files/{MIRA}/7/1.txt"}), "b"],
        [Call("Read", {"file_path": "/raven/files/0/7/1.txt"}), "c"],
        [Call("Read", {"file_path": f"/raven/files/{MIRA}/7/../../x"}), "d"],
    )
    for text in ("1", "2", "3", "4"):
        world.types(text)
    owen, both = codes(world, OWEN), codes(world, MIRA, OWEN)
    assert [each.chats for each in answers(world)] == [owen, both, both, ("all",)]
    assert "PRIVATE" not in str(answers(world)) and "'bytes': 7" in str(answers(world)[1])


def test_an_edit_takes_the_traces_and_the_conversation_goes_on_with_new_ones(world: World, messages: Any) -> None:
    """The new ones can have the old words again, so they name the chat too."""
    world.types("0")
    world.agent.sdk.will([reads(MIRA), "a"])
    world.types("1")
    world.edits(messages[MIRA], "LION")
    world.settle()
    assert [each.about for each in answers(world)] == ["0"]
    world.types("2")
    world.start()
    world.types("3")
    assert [each.about for each in answers(world)] == ["0", "2", "3"]
    assert answers(world)[-1].chats == codes(world, MIRA)
    world.edits(messages[MIRA], "TIGER")
    world.settle()
    assert [each.about for each in answers(world)] == ["0"]


def test_an_edit_in_a_chat_that_it_never_read_changes_nothing(world: World, messages: Any) -> None:
    world.agent.sdk.will([reads(OWEN), "a"])
    world.types("1")
    world.edits(messages[MIRA], "LION")
    world.settle()
    world.agent.sdk.will([reads(MIRA), "b"])  # It reads her chat only now, without the old words.
    world.types("2")
    assert [each.about for each in answers(world)] == ["1", "2"]


def test_a_reply_to_a_card_that_came_by_itself_brings_its_chat(world: World) -> None:
    world.writes(MIRA, "ZEBRA")
    world.claude.will("a zebra?")
    world.wait(5)
    world.replies("shorter", to=world.button("Send")[0])
    world.types("1")
    assert [each.chats for each in answers(world)] == [codes(world, MIRA)] * 2


def test_a_reply_to_a_card_of_an_earlier_conversation_brings_all_chats(world: World, messages: Any) -> None:
    """That one could have put words of any chat in it."""
    world.agent.sdk.will([reads(MIRA), card(world, MIRA, "sure"), "It is there."])
    world.types("1")
    world.replies("shorter", to=world.button("Send")[0])
    world.types("/clear")
    world.types("/inbox")
    world.tap("Mira")
    world.replies("longer", to=world.button("Send")[0])
    mira = codes(world, MIRA)
    assert [each.chats for each in answers(world)] == [mira, mira, ("all",)]


def test_after_a_shell_an_edit_in_any_chat_counts(world: World, messages: Any) -> None:
    world.agent.sdk.will([Call("Bash", {"command": "cat /chats/*"}), "a"])
    world.types("1")
    world.edits(messages[MIRA], "LION")
    world.settle()
    assert answers(world) == []


def test_an_edit_during_an_answer_leaves_no_trace_of_it(world: World, messages: Any) -> None:
    world.agent.sdk.will([reads(MIRA), "a"])
    world.agent.hold()
    world.types("1")
    world.edits(messages[MIRA], "LION")
    world.settle()
    world.agent_goes_on()
    world.settle()
    assert "a" in world.told and answers(world) == []


def test_the_log_and_the_state_of_the_bot_have_nothing_of_a_trace(world: World, messages: Any) -> None:
    world.agent.sdk.will([reads(MIRA), "ok"])
    world.types("one")
    state = (world.data / "agent/state.json").read_text()
    assert json.loads(state)["reads"] == [str(MIRA)]
    assert "PRIVATE" not in state + "".join(world.log)
