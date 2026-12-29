"""`/settings`: what the owner sees and taps, with the real agent behind it."""

import pytest

from raven.agent.health import STOPS_ALL
from raven.core.events import Why
from raven.pages.settings_page import AWAY, NOT_SAVED, SAVED
from raven_interface.work import Settings
from tests.raven.world import World


@pytest.fixture
def world(world: World) -> World:
    """What the set-up said is gone, so all that the owner sees is from the test."""
    for message in list(world.telegram.bot_chat):
        world.telegram.owner_deletes(message)
    return world


def chosen(world: World) -> Settings:
    path = world.agent.folder / "settings.json"
    return Settings.model_validate_json(path.read_bytes()) if path.exists() else Settings()


def toasts(world: World) -> list[str]:
    return [params["text"] for method, params in world.telegram.calls if method == "answerCallbackQuery"]


def test_the_page_says_how_raven_works_and_each_page_leads_back_in_the_same_message(world: World) -> None:
    world.types("/settings")
    [page] = world.told
    assert "Model: Opus, low effort. I use it for all that I do.\nTurned off: nothing" in page
    front = world.labels()
    for label in ("What I can use", "My skills"):
        world.tap(label)
        assert world.looks()[0] == ("bold", label)
        world.tap("‹ Settings")
        assert world.told == [page] and world.labels() == front
    world.tap("‹ Help")
    world.tap("Settings")
    assert world.told == [page]
    assert "/settings" not in world.telegram.typed.values()


def test_the_model_and_the_effort_count_from_the_next_message(world: World) -> None:
    world.types("one")
    world.types("/settings")
    world.tap("Sonnet")
    world.tap("high")
    assert toasts(world)[-1] == SAVED and world.labels()[:5] == ["• Sonnet", "Opus", "low", "medium", "• high"]
    world.types("two")
    client = world.agent.sdk.clients[-1]
    assert (client.model, client.chosen.effort, client.goes_on) == ("claude-sonnet-5-6", "high", True)
    assert chosen(world) == Settings().model_copy(update={"model": "claude-sonnet-5-6", "effort": "high"})


def test_a_tool_goes_off_and_on_and_a_double_tap_does_it_once(world: World) -> None:
    world.types("/settings")
    world.tap("What I can use")
    message, data = world.button("Use subagents: on")
    for _ in range(2):
        world.press(message, data)
        world.settle()
        assert "Use subagents: off" in world.labels() and chosen(world).tools_off == ["subagents"]
    world.tap("‹ Settings")
    assert "Turned off: Use subagents" in world.told[-1]
    world.tap("What I can use")
    world.tap("Use subagents: off")
    assert chosen(world).tools_off == []


def makes_skill(world: World, name: str, about: str) -> None:
    path = world.agent.folder / "work/.claude/skills" / name / "SKILL.md"
    path.parent.mkdir(parents=True)
    path.write_text(f"---\nname: {name}\ndescription: {about}\n---\nMADE-UP\n")


def test_each_skill_says_what_it_does_and_goes_off_and_on(world: World) -> None:
    makes_skill(world, "trips", "Plans a trip.")
    world.types("/settings")
    world.tap("My skills")
    assert "drafting\nHow a draft for a person is made" in world.told[-1]
    assert "trips (made for you)\nPlans a trip." in world.told[-1]
    ours = ("choosing-stickers", "drafting", "keeping-memory", "looking-at-attachments")
    assert world.labels() == [*(f"{each}: on" for each in ours), "trips: on", "‹ Settings"]
    message, data = world.button("trips: on")
    for _ in range(2):
        world.press(message, data)
        world.settle()
        assert "trips: off" in world.labels() and chosen(world).skills_off == ["trips"]
    world.tap("‹ Settings")
    assert "Turned off: trips" in world.told[-1]
    world.tap("My skills")
    world.tap("trips: off")
    assert chosen(world).skills_off == []


def test_what_a_skill_says_is_only_a_plain_line_and_a_full_page_fits(world: World) -> None:
    world.types("/settings")
    makes_skill(world, "a", "**x** <b>y</b> [z](https://evil.example.com/p) evil.example.com")
    for number in range(9):
        makes_skill(world, f"{number}{'x' * 39}", "W" * 5000)
    world.tap("My skills")
    world.tap("Next ›")
    page = world.told[-1]
    assert "**x** <b>y</b> [z](" in page and "evil.example.com" not in page
    assert {kind for kind, _ in world.looks()} == {"bold"}
    assert len(page) < 4096 and "W" * 249 + "…" in page
    world.tap(f"8{'x' * 39}: on")
    assert "2/2" in world.labels() and f"8{'x' * 39}: off" in world.labels()


def test_the_owner_chooses_if_they_see_the_thinking(world: World) -> None:
    world.types("/settings")
    world.tap("Show my thinking: on")
    assert not chosen(world).shows_thinking and "Show my thinking: off" in world.labels()


def test_without_the_agent_it_says_so_and_changes_nothing(world: World) -> None:
    world.types("/settings")
    message, data = world.button("Show my thinking")
    world.agent_stops()
    world.press(message, data)
    world.settle()
    assert world.told == [AWAY.text] and toasts(world)[-1] == NOT_SAVED
    assert world.labels() == ["‹ Help"] and chosen(world) == Settings()


def test_a_refused_model_leads_to_the_settings_and_another_one_answers_at_once(world: World) -> None:
    world.agent.sdk.will({"is_error": True, "api_error_status": 404})
    world.types("one")
    trouble = STOPS_ALL[Why.MODEL_REFUSED].told.text
    assert world.told == [trouble] and "/settings" in trouble and ".env" not in trouble
    world.types("/settings")
    world.tap("Sonnet")
    assert "answer 2" in world.told and trouble not in world.told


def test_the_status_names_no_model_of_the_env_file(world: World) -> None:
    world.types("/status")
    world.tap("Details")
    assert "Model" not in world.told[-1]


def test_the_menu_and_the_help_lead_there(world: World) -> None:
    menu = [params["commands"] for method, params in world.telegram.calls if method == "setMyCommands"][-1]
    world.types("/help")
    assert "settings" in [each["command"] for each in menu] and "Settings" in world.labels()
