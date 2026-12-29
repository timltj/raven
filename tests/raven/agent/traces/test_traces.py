"""Each answer of the agent is one trace, whoever stops and whatever fails, and it follows the rule for what is forgotten."""

import json
from typing import Any

import pytest

from raven.agent.traces.trace import Trace
from tests.raven.cards import card
from tests.raven.fake_sdk import Call, Dies, Uses
from tests.raven.harness import MIRA, OWEN, Harness


@pytest.fixture
def harness(harness: Harness) -> Harness:
    """With traces."""
    harness.settings = {"TRACES": "on"}
    harness.start()
    harness.settle()
    return harness


def reads(person: int, tool: str = "Read") -> Call:
    return Call(tool, {"file_path" if tool == "Read" else "path": f"/chats/{person}.jsonl"})


def answers(harness: Harness) -> list[Trace]:
    """The traces that are in MLflow now."""
    return [each for each in harness.mlflow.traces if each.kind == "conversation"]


def test_an_answer_is_one_trace_with_its_steps_its_own_cost_and_its_line_in_the_log(harness: Harness) -> None:
    harness.types("one")
    harness.agent.sdk.will([Call("WebSearch", {"query": "lakes"}, "a lake"), "Go to the lake."])
    harness.types("where to?")
    first, second = answers(harness)
    assert [each.name for each in second.steps] == ["Claude", "Claude", "WebSearch", "Claude", "Claude"]
    search = second.steps[2]
    assert (search.given, search.result, search.failed) == ({"query": "lakes"}, "a lake", False)
    assert "Hm." in str(second.steps[0].result) and second.instructions == "RULES"
    assert second.began <= search.began <= search.ended <= second.ended and first.ended <= second.began
    assert (second.about, second.answer, second.why) == ("where to?", "Go to the lake.", "")
    assert "where to?" in str(second.request) and "one" not in str(second.request)
    assert first.cost == second.cost == pytest.approx(0.01)  # The SDK adds them up.
    assert (second.model, second.effort) == ("made up", "medium") and first.session == second.session
    lines = harness.events("agent_answered")
    assert [f"run={each.run} " in line for each, line in zip((first, second), lines, strict=True)] == [True, True]


def test_what_a_subagent_did_is_within_its_step(harness: Harness) -> None:
    harness.agent.sdk.will(
        [Call("Agent", {"prompt": "look"}, "found"), Call("WebSearch", {"query": "x"}, "y", within=0), "ok"]
    )
    harness.types("look for it")
    [trace] = answers(harness)
    names = {each.id: each.name for each in trace.steps}
    [search] = [each for each in trace.steps if each.name == "WebSearch"]
    assert names[search.within] == "Agent"
    [agent] = [each for each in trace.steps if each.name == "Agent"]
    assert agent.began <= search.began <= search.ended <= agent.ended  # Its result came before that.


def test_an_answer_that_failed_is_a_trace_with_the_reason(harness: Harness) -> None:
    harness.agent.sdk.will({"stop_reason": "refusal"})
    harness.types("one")
    [trace] = answers(harness)
    assert trace.why == "declined" and trace.steps


def test_an_engine_that_ends_twice_leaves_one_trace(harness: Harness) -> None:
    harness.agent.sdk.will(Dies(), Dies())
    harness.types("one")
    [trace] = answers(harness)
    assert trace.why == "unusable" and trace.chats == ("all",)  # Nobody knows what the first try read.


def test_a_restart_of_the_bot_in_the_middle_leaves_one_trace(harness: Harness) -> None:
    harness.agent.hold()
    harness.types("one")
    harness.start()
    harness.settle()
    harness.agent_goes_on()
    harness.settle()
    assert len(answers(harness)) == 1


@pytest.mark.parametrize("how", ["away", "off"])
def test_without_mlflow_raven_works_the_same(harness: Harness, how: str) -> None:
    harness.mlflow.is_on = False
    if how == "off":
        harness.settings = {"TRACES": "off"}
        harness.start()
    harness.types("one")
    assert "answer 1" in harness.told and harness.mlflow.traces == []


def test_half_an_emoji_in_a_result_loses_no_answer_and_no_trace(harness: Harness) -> None:
    harness.agent.sdk.will([Call("WebSearch", {"query": "x"}, "cut \ud83d"), "ok"])
    harness.types("one")
    assert "ok" in harness.told and len(answers(harness)) == 1


def test_what_became_of_a_card_of_the_conversation_is_on_the_trace_of_its_answer(
    harness: Harness, messages: Any
) -> None:
    harness.agent.sdk.will([card(harness, MIRA, "sure"), "It is there."])
    harness.types("tell mira yes")
    harness.tap("Send")
    [trace] = answers(harness)
    assert harness.mlflow.feedback[trace.run][0] == "sent"


# --- what must not be in one ---


@pytest.mark.parametrize(
    "call",
    [
        Call("Bash", {"command": "cat plan.txt"}),
        Call("Read", {"file_path": "/chats/../raven/files/plan.txt"}),
        Call("A tool that is new", {}),
    ],
)
def test_what_can_be_from_an_attachment_is_there_only_with_its_size(harness: Harness, call: Call) -> None:
    harness.agent.sdk.will([call, "ok"])
    harness.types("what is in it?")
    [trace] = answers(harness)
    assert "PRIVATE" not in str(trace) and "'bytes': 7" in str(trace)


def test_a_chat_is_quoted_and_a_picture_never(harness: Harness) -> None:
    picture = [{"type": "image", "source": {"media_type": "image/png", "data": "PICTURE="}}]
    harness.agent.sdk.will([reads(MIRA), Call("Read", {"file_path": "/chats/x.png"}, picture), "ok"])
    harness.types("and?")
    assert "PRIVATE" in str(answers(harness)) and "PICTURE" not in str(answers(harness))


# --- what is forgotten ---


@pytest.fixture
def messages(harness: Harness) -> dict[int, Any]:
    found = {person: harness.writes(person, "ZEBRA") for person in (MIRA, OWEN)}
    harness.settle()
    return found


def codes(harness: Harness, *chats: int) -> tuple[str, ...]:
    return tuple(sorted(harness.bot.log.code_of(chat) for chat in chats))


def test_a_trace_names_each_chat_that_the_conversation_read_until_new(harness: Harness, messages: Any) -> None:
    index = Call("Read", {"file_path": "/chats/index.json"})
    harness.agent.sdk.will([index, "a"], [reads(MIRA), "b"], [reads(OWEN, "Grep"), "c"], "d", [Call("Bash", {}), "e"])
    for text in ("1", "2", "3", "4", "5", "/clear", "6"):
        harness.types(text)
    both = codes(harness, MIRA, OWEN)
    assert [each.chats for each in answers(harness)] == [(), codes(harness, MIRA), both, both, ("all",), ()]


def test_an_attachment_counts_for_its_chat_and_is_never_quoted(harness: Harness, messages: Any) -> None:
    number = harness.sends_file(OWEN, b"PRIVATE", "a.txt")["message_id"]
    harness.settle()
    harness.agent.sdk.will(
        [Uses("get_file", lambda: {"chat": OWEN, "number": number}), "a"],
        [Call("Read", {"file_path": f"/raven/files/{MIRA}/7/1.txt"}), "b"],
        [Call("Read", {"file_path": "/raven/files/0/7/1.txt"}), "c"],
        [Call("Read", {"file_path": f"/raven/files/{MIRA}/7/../../x"}), "d"],
    )
    for text in ("1", "2", "3", "4"):
        harness.types(text)
    owen, both = codes(harness, OWEN), codes(harness, MIRA, OWEN)
    assert [each.chats for each in answers(harness)] == [owen, both, both, ("all",)]
    assert "PRIVATE" not in str(answers(harness)) and "'bytes': 7" in str(answers(harness)[1])


def test_an_edit_takes_the_traces_and_the_conversation_goes_on_with_new_ones(harness: Harness, messages: Any) -> None:
    """The new ones can have the old words again, so they name the chat too."""
    harness.types("0")
    harness.agent.sdk.will([reads(MIRA), "a"])
    harness.types("1")
    harness.edits(messages[MIRA], "LION")
    harness.settle()
    assert [each.about for each in answers(harness)] == ["0"]
    harness.types("2")
    harness.start()
    harness.types("3")
    assert [each.about for each in answers(harness)] == ["0", "2", "3"]
    assert answers(harness)[-1].chats == codes(harness, MIRA)
    harness.edits(messages[MIRA], "TIGER")
    harness.settle()
    assert [each.about for each in answers(harness)] == ["0"]


def test_a_reply_to_a_card_that_came_by_itself_brings_its_chat(harness: Harness) -> None:
    harness.writes(MIRA, "ZEBRA")
    harness.claude.will("a zebra?")
    harness.wait(5)
    harness.replies("shorter", to=harness.button("Send")[0])
    harness.types("1")
    assert [each.chats for each in answers(harness)] == [codes(harness, MIRA)] * 2


def test_a_reply_to_a_card_of_an_earlier_conversation_brings_all_chats(harness: Harness, messages: Any) -> None:
    """That one could have put words of any chat in it."""
    harness.agent.sdk.will([reads(MIRA), card(harness, MIRA, "sure"), "It is there."])
    harness.types("1")
    harness.replies("shorter", to=harness.button("Send")[0])
    harness.types("/clear")
    harness.types("/inbox")
    harness.tap("Mira")
    harness.replies("longer", to=harness.button("Send")[0])
    mira = codes(harness, MIRA)
    assert [each.chats for each in answers(harness)] == [mira, mira, ("all",)]


def test_an_edit_during_an_answer_leaves_no_trace_of_it(harness: Harness, messages: Any) -> None:
    harness.agent.sdk.will([reads(MIRA), "a"])
    harness.agent.hold()
    harness.types("1")
    harness.edits(messages[MIRA], "LION")
    harness.settle()
    harness.agent_goes_on()
    harness.settle()
    assert "a" in harness.told and answers(harness) == []


def test_the_log_and_the_state_of_the_bot_have_nothing_of_a_trace(harness: Harness, messages: Any) -> None:
    harness.agent.sdk.will([reads(MIRA), "ok"])
    harness.types("one")
    state = (harness.data / "agent/state.json").read_text()
    assert json.loads(state)["reads"] == [str(MIRA)]
    assert "PRIVATE" not in state + "".join(harness.log)
