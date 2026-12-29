"""`/settings`: what the owner sees and taps, with the real agent behind it."""

import pytest

from raven.agent.health import STOPS_ALL
from raven.core.events import Why
from raven.pages.settings_page import AWAY, NOT_SAVED, SAVED
from raven_interface.work import Settings
from tests.raven.harness import Harness


@pytest.fixture
def harness(harness: Harness) -> Harness:
    """What the set-up said is gone, so all that the owner sees is from the test."""
    for message in list(harness.telegram.bot_chat):
        harness.telegram.owner_deletes(message)
    return harness


def chosen(harness: Harness) -> Settings:
    path = harness.agent.folder / "settings.json"
    return Settings.model_validate_json(path.read_bytes()) if path.exists() else Settings()


def toasts(harness: Harness) -> list[str]:
    return [params["text"] for method, params in harness.telegram.calls if method == "answerCallbackQuery"]


def test_the_page_says_how_raven_works_and_each_page_leads_back_in_the_same_message(harness: Harness) -> None:
    harness.types("/settings")
    [page] = harness.told
    assert "Model: Opus, low effort. I use it for all that I do.\nTurned off: nothing" in page
    front = harness.labels()
    for label in ("What I can use", "My skills"):
        harness.tap(label)
        assert harness.looks()[0] == ("bold", label)
        harness.tap("‹ Settings")
        assert harness.told == [page] and harness.labels() == front
    harness.tap("‹ Help")
    harness.tap("Settings")
    assert harness.told == [page]
    assert "/settings" not in harness.telegram.typed.values()


def test_the_model_and_the_effort_count_from_the_next_message(harness: Harness) -> None:
    harness.types("one")
    harness.types("/settings")
    harness.tap("Sonnet")
    harness.tap("high")
    assert toasts(harness)[-1] == SAVED and harness.labels()[:5] == ["• Sonnet", "Opus", "low", "medium", "• high"]
    harness.types("two")
    client = harness.agent.sdk.clients[-1]
    assert (client.model, client.chosen.effort, client.goes_on) == ("claude-sonnet-5-6", "high", True)
    assert chosen(harness) == Settings().model_copy(update={"model": "claude-sonnet-5-6", "effort": "high"})


def test_a_tool_goes_off_and_on_and_a_double_tap_does_it_once(harness: Harness) -> None:
    harness.types("/settings")
    harness.tap("What I can use")
    message, data = harness.button("Use subagents: on")
    for _ in range(2):
        harness.press(message, data)
        harness.settle()
        assert "Use subagents: off" in harness.labels() and chosen(harness).tools_off == ["subagents"]
    harness.tap("‹ Settings")
    assert "Turned off: Use subagents" in harness.told[-1]
    harness.tap("What I can use")
    harness.tap("Use subagents: off")
    assert chosen(harness).tools_off == []


def makes_skill(harness: Harness, name: str, about: str) -> None:
    path = harness.agent.folder / "work/.claude/skills" / name / "SKILL.md"
    path.parent.mkdir(parents=True)
    path.write_text(f"---\nname: {name}\ndescription: {about}\n---\nMADE-UP\n")


def test_each_skill_says_what_it_does_and_goes_off_and_on(harness: Harness) -> None:
    makes_skill(harness, "trips", "Plans a trip.")
    harness.types("/settings")
    harness.tap("My skills")
    assert "drafting\nHow a draft for a person is made" in harness.told[-1]
    assert "trips (made for you)\nPlans a trip." in harness.told[-1]
    ours = ("choosing-stickers", "drafting", "keeping-memory", "looking-at-attachments")
    assert harness.labels() == [*(f"{each}: on" for each in ours), "trips: on", "‹ Settings"]
    message, data = harness.button("trips: on")
    for _ in range(2):
        harness.press(message, data)
        harness.settle()
        assert "trips: off" in harness.labels() and chosen(harness).skills_off == ["trips"]
    harness.tap("‹ Settings")
    assert "Turned off: trips" in harness.told[-1]
    harness.tap("My skills")
    harness.tap("trips: off")
    assert chosen(harness).skills_off == []


def test_what_a_skill_says_is_only_a_plain_line_and_a_full_page_fits(harness: Harness) -> None:
    harness.types("/settings")
    makes_skill(harness, "a", "**x** <b>y</b> [z](https://evil.example.com/p) evil.example.com")
    for number in range(9):
        makes_skill(harness, f"{number}{'x' * 39}", "W" * 300)
    harness.tap("My skills")
    harness.tap("Next ›")
    page = harness.told[-1]
    assert "**x** <b>y</b> [z](" in page and "evil.example.com" not in page
    assert {kind for kind, _ in harness.looks()} == {"bold"}
    assert len(page) < 4096 and "W" * 249 + "…" in page
    harness.tap(f"8{'x' * 39}: on")
    assert "2/2" in harness.labels() and f"8{'x' * 39}: off" in harness.labels()


def test_without_the_agent_it_says_so_and_changes_nothing(harness: Harness) -> None:
    harness.types("/settings")
    message, data = harness.button("Show my thinking")
    harness.agent_stops()
    harness.press(message, data)
    harness.settle()
    assert harness.told == [AWAY.text] and toasts(harness)[-1] == NOT_SAVED
    assert harness.labels() == ["‹ Help"] and chosen(harness) == Settings()


def test_a_refused_model_leads_to_the_settings_and_another_one_answers_at_once(harness: Harness) -> None:
    harness.agent.sdk.will({"is_error": True, "api_error_status": 404})
    harness.types("one")
    trouble = STOPS_ALL[Why.MODEL_REFUSED].told.text
    assert harness.told == [trouble] and "/settings" in trouble and ".env" not in trouble
    harness.types("/settings")
    harness.tap("Sonnet")
    assert "answer 2" in harness.told and trouble not in harness.told
