"""The help: a front page, a page for each topic, and what the settings change in them."""

from collections.abc import Callable

import pytest

from tests.raven.harness import Harness

FRONT = """Hi, I'm Raven
I read your chats and write replies for you. You decide what gets sent.

You can just talk to me:
"tell Ben I'm late"
"what did Ben say about Friday?"
"Mira's cat is called Biscuit"

Want to know more? Pick a topic."""
TOPICS = [
    "Drafts",
    "Write to someone",
    "Questions",
    "Files and links",
    "Memory",
    "Stickers",
    "Alerts and tidying",
    "Limits and privacy",
]

Give = Callable[..., Harness]


@pytest.fixture
def give(harness: Harness) -> Give:
    """The app starts again with these settings."""

    def restart(**settings: str) -> Harness:
        harness.settings = settings
        harness.start()
        harness.settle()
        return harness

    return restart


def topic(harness: Harness, name: str) -> str:
    """What the page of this topic says."""
    harness.types("/help")
    harness.tap(name)
    return harness.told[-1]


def test_the_front_page_has_things_to_type_each_topic_and_the_status(harness: Harness) -> None:
    harness.types("/help")
    assert harness.told[-1] == FRONT and harness.looks() == [("bold", "Hi, I'm Raven")]
    assert harness.labels() == [*TOPICS, "Settings", "Status"]
    assert "/help" not in harness.telegram.typed.values()


def test_an_unknown_command_gets_the_help_and_stays_so_that_the_owner_sees_their_mistake(harness: Harness) -> None:
    harness.types("/statsu")
    harness.types("/statsu now")
    assert harness.told.count(FRONT) == 1 and harness.told[-1] == FRONT
    assert [*harness.telegram.typed.values()][-2:] == ["/statsu", "/statsu now"]


def test_the_owner_can_go_through_all_topics_in_one_message(harness: Harness) -> None:
    topic(harness, "Drafts")
    count = len(harness.told)
    for name in TOPICS:
        assert harness.looks()[0] == ("bold", name)
        assert f"{TOPICS.index(name) + 1} of 8" in harness.labels() and harness.labels()[-1] == "‹ Help"
        harness.tap("›")
    assert harness.looks()[0] == ("bold", "Drafts") and len(harness.told) == count
    harness.tap("‹ Help")
    assert harness.told[-1] == FRONT and len(harness.told) == count


# --- the settings ---

OFF = "You can turn it on in the .env file."


def test_the_hours_and_the_number_of_messages_come_from_the_settings(give: Give) -> None:
    harness = give()
    alerts = topic(harness, "Alerts")
    assert "At 21:00 I send" in alerts and "Between 0:00 and 8:00 I only" in alerts
    assert "the last 200 messages" in topic(harness, "Questions")
    harness = give(DIGEST="19", NIGHT="22-7", MESSAGES_KEPT="150")
    alerts = topic(harness, "Alerts")
    assert "At 19:00 I send" in alerts and "Between 22:00 and 7:00 I only" in alerts
    assert "the last 150 messages" in topic(harness, "Questions")


def test_a_digest_or_a_night_that_is_off_is_shown_as_off(give: Give) -> None:
    harness = give(DIGEST="off")
    alerts = topic(harness, "Alerts")
    assert alerts.split("\n")[1] == f"The daily list of who's waiting is off. {OFF}"
    assert "I send you a short list" not in alerts and "Between 0:00 and 8:00" in alerts
    harness = give(NIGHT="off")
    alerts = topic(harness, "Alerts")
    assert alerts.split("\n")[1] == f"The quiet time at night is off. {OFF}"
    assert "Between" not in alerts and "At 21:00" in alerts
