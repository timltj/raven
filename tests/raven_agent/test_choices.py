"""The settings: over the real calls to the agent, and what the SDK gets of them."""

import asyncio
import json
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import httpx2
import pytest

from raven.agent.client import AgentAway, AgentClient
from raven_agent.choices import Chosen
from raven_agent.skills import Skills
from raven_interface.events import Event, Thinking
from raven_interface.work import ModelChoice, NewConversation, Settings, new_id
from tests.raven.fake_sdk import FakeSdk
from tests.raven_agent.test_conversation import Talk, until, words


@pytest.fixture
def talk(tmp_path: Path) -> Iterator[Talk]:
    talk = Talk(tmp_path / "agent")
    yield talk
    if talk.agent.is_on:
        talk.agent.stop()


def change(talk: Talk, **values: Any) -> Settings:
    now = talk.client.choices().settings
    return talk.client.choose(now.model_copy(update=values)).settings


def test_the_agent_says_what_can_be_chosen(talk: Talk) -> None:
    choices = talk.client.choices()
    assert (choices.settings.model, choices.settings.effort) == ("claude-opus-5-6", "low")
    # Not Fable, and not the old one: the engine doesn't say that it has the mode "auto".
    assert [each.id for each in choices.models] == ["claude-sonnet-5-6", "claude-opus-5-6"]
    assert {level for each in choices.models for level in each.efforts} == {"low", "medium", "high"}
    assert "Use subagents" in [each.name for each in choices.tools]


def test_another_model_counts_from_the_next_words_with_the_same_client(talk: Talk) -> None:
    talk.says("one")
    change(talk, model="claude-sonnet-5-6")
    talk.says("two")
    [client] = talk.sdk.clients
    assert client.model == "claude-sonnet-5-6" and [len(each) for each in talk.sdk.sessions.values()] == [2]


@pytest.mark.parametrize("values", [{"effort": "high"}, {"tools_off": ["web_pages"]}, {"skills_off": ["drafting"]}])
def test_all_else_counts_from_the_next_words_with_a_new_client_in_the_same_session(
    talk: Talk, values: dict[str, Any]
) -> None:
    talk.says("one")
    change(talk, **values)
    talk.says("two")
    talk.says("three")
    first, second = talk.sdk.clients
    assert not first.is_connected and second.goes_on and second.chosen == Settings().model_copy(update=values)
    assert [len(each) for each in talk.sdk.sessions.values()] == [3]


def test_what_is_only_for_the_owner_needs_no_new_client(talk: Talk) -> None:
    talk.says("one")
    change(talk, shows_thinking=False)
    talk.says("two")
    assert len(talk.sdk.clients) == 1


def test_a_change_during_an_answer_does_not_end_it_and_counts_for_what_comes_after(talk: Talk) -> None:
    talk.agent.hold()
    first, _ = talk.begins(words("one"))
    until(lambda: talk.sdk.is_held)
    change(talk, effort="high")
    second, _ = talk.begins(words("two"))
    assert len(talk.sdk.prompts) == 1  # They wait for the new client.
    talk.agent.release()
    assert (first.result(5).text, second.result(5).text) == ("answer 1", "answer 2")
    assert [each.chosen.effort for each in talk.sdk.clients] == ["low", "high"]


def test_new_still_ends_an_answer_that_hangs_after_a_change(talk: Talk) -> None:
    talk.agent.hold()
    talk.sdk.ignores_interrupts = True
    first, _ = talk.begins(words("one"))
    until(lambda: talk.sdk.is_held)
    change(talk, effort="high")
    talk.begins(words("two"))
    talk.sdk.holds = False
    talk.client.do(NewConversation(id=new_id()), lambda event: None)
    assert first.result(5).text == "answer 1"


def test_the_settings_are_there_after_a_restart(talk: Talk) -> None:
    changed = change(talk, model="claude-sonnet-5-6", tools_off=["subagents"])
    talk.agent.stop()
    talk.agent.start()
    assert talk.client.choices().settings == changed
    talk.says("one")
    assert talk.sdk.clients[-1].chosen == changed


def test_without_the_thinking_none_is_given(talk: Talk) -> None:
    def thoughts() -> list[Event]:
        events: list[Event] = []
        talk.client.do(words("one"), events.append)
        return [each for each in events if isinstance(each, Thinking)]

    assert thoughts()
    change(talk, shows_thinking=False)
    assert thoughts() == []


@pytest.mark.parametrize(
    "values",
    [
        {"model": "claude-old-1"},
        {"model": "claude-fable-5-2"},
        {"model": "nobody"},
        {"tools_off": ["x"]},
        {"skills_off": ["x"]},
        {"effort": "max"},
    ],
)
def test_what_can_not_be_chosen_changes_nothing(talk: Talk, values: dict[str, Any]) -> None:
    with pytest.raises(AgentAway):
        change(talk, **values)
    assert talk.client.choices().settings == Settings()


def test_a_new_skill_counts_from_the_next_words_in_the_same_session(talk: Talk) -> None:
    talk.says("make a skill for this")
    its = talk.agent.folder / "work/.claude/skills/trips/SKILL.md"
    its.parent.mkdir()
    its.write_text("---\ndescription: Plans a trip.\n---\n")
    talk.says("two")
    talk.says("three")
    first, second = talk.sdk.clients
    assert not first.is_connected and second.goes_on
    assert "trips" in [each.id for each in talk.client.choices().skills]


def test_a_skill_that_is_off_and_gone_does_not_block_the_settings(talk: Talk) -> None:
    its = talk.agent.folder / "work/.claude/skills/trips/SKILL.md"
    its.parent.mkdir(parents=True)
    its.write_text("MADE-UP")
    change(talk, skills_off=["trips"])
    its.unlink()
    assert change(talk, effort="high").skills_off == ["trips"]


def test_the_file_of_an_older_raven_gets_the_new_model_once_and_keeps_all_else(tmp_path: Path) -> None:
    """It could also have what nobody can choose any more, such as the effort "max"."""

    def chosen() -> Chosen:
        return Chosen(path, FakeSdk().models, Skills(tmp_path / "work"))

    path = tmp_path / "settings.json"
    old = {"model": "claude-fable-5-2", "effort": "max", "drafts_model": "claude-sonnet-5-6", "drafts_effort": "max"}
    keeps = {"tools_off": ["subagents"], "skills_off": ["drafting"], "shows_thinking": False}
    path.write_text(json.dumps({**old, **keeps, "skills_off": ["deep-research", "drafting"]}))
    assert chosen().now == Settings.model_validate(keeps)
    asyncio.run(chosen().change(chosen().now.model_copy(update={"effort": "high"})))
    assert chosen().now.effort == "high"


def test_the_loop_of_the_bot_waits_for_the_settings_only_for_a_moment(talk: Talk) -> None:
    waits = list[float]()

    class Line(httpx2.BaseTransport):
        def handle_request(self, request: httpx2.Request) -> httpx2.Response:
            waits.extend(request.extensions["timeout"].values())
            return talk.agent.handle_request(request)

    client = AgentClient(Line())
    client.choose(client.choices().settings)
    assert waits and max(waits) <= 2


def test_two_looks_at_once_start_one_engine(talk: Talk) -> None:
    asked = []

    async def models() -> list[ModelChoice]:
        asked.append(1)
        await asyncio.sleep(0)
        return [ModelChoice(id="a", name="A")]

    async def look_twice() -> None:
        chosen = Chosen(talk.agent.folder / "other.json", models, Skills(talk.agent.folder / "other"))
        await asyncio.gather(chosen.choices(), chosen.choices())

    asyncio.run(look_twice())
    assert asked == [1]
