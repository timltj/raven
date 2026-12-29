"""When the bot makes a sound. From 00:00 to 08:00, only for an urgent chat or for what the owner asked for."""

import pytest

from tests.raven.cards import asks, card
from tests.raven.harness import MIRA, OWEN, Harness


@pytest.fixture
def night(harness: Harness) -> Harness:
    harness.go("2026-12-27 00:00")
    harness.telegram.sounds.clear()
    return harness


def rang(harness: Harness) -> list[str]:
    """The drafts that made a sound, without the new messages above them."""
    return [f"Draft for {text.partition('Draft for ')[2]}" for text in harness.telegram.sounds]


def test_a_card_at_night_is_silent_and_one_by_day_is_not(night: Harness) -> None:
    night.draft("yo")
    assert night.cards() and night.telegram.sounds == []
    night.go("2026-12-27 07:59")
    night.draft("hey", person=OWEN)
    assert night.cards("Owen") and night.telegram.sounds == []
    night.go("2026-12-27 08:00")
    night.owner_writes(OWEN, "yo")
    night.draft("hello", person=OWEN)
    assert rang(night) == ["Draft for Owen\n\nhello"]


def test_an_urgent_chat_rings_once_at_night_also_if_a_silent_card_is_there(night: Harness) -> None:
    night.draft("yo")
    for bubble in ("omw", "omw!!"):
        night.claude.will(bubble, urgent=True)
        night.writes(MIRA, "im locked out")
        night.settle()
        night.wait(5)
    assert rang(night) == ["Draft for Mira\n\nomw"]


def test_what_the_owner_typed_at_night_is_answered_with_a_sound(night: Harness) -> None:
    night.draft("yo")
    asks(night, card(night, MIRA, "yo yo"), "Here it is.", text="more fun")
    assert rang(night)[0] == "Draft for Mira\n\nyo yo" and night.telegram.sounds[1:] == ["Here it is."]


def test_the_connection_is_told_without_a_sound_at_night(night: Harness) -> None:
    night.connect(enabled=False)
    night.settle()
    assert any(text.startswith("Disconnected") for text in night.told)
    assert night.telegram.sounds == []
