"""The help: a front page, a page for each topic, and what the settings change in them."""

import textwrap
from collections.abc import Callable

import pytest

from tests.raven.world import World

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
WIDTH, HEIGHT = 40, 34  # About what the screen of a phone shows, with the rows of buttons.

Give = Callable[..., World]


@pytest.fixture
def give(world: World) -> Give:
    """The app starts again with these settings."""

    def restart(**settings: str) -> World:
        world.settings = settings
        world.start()
        world.settle()
        return world

    return restart


def topic(world: World, name: str) -> str:
    """What the page of this topic says."""
    world.types("/help")
    world.tap(name)
    return world.told[-1]


def test_the_front_page_has_things_to_type_each_topic_and_the_status(world: World) -> None:
    world.types("/help")
    assert world.told[-1] == FRONT and world.looks() == [("bold", "Hi, I'm Raven")]
    assert world.labels() == [*TOPICS, "Settings", "Status"]
    assert "/help" not in world.telegram.typed.values()


def test_an_unknown_command_gets_the_help_and_stays_so_that_the_owner_sees_their_mistake(world: World) -> None:
    world.types("/statsu")
    world.types("/statsu now")
    assert world.told.count(FRONT) == 1 and world.told[-1] == FRONT
    assert [*world.telegram.typed.values()][-2:] == ["/statsu", "/statsu now"]


@pytest.mark.parametrize(("label", "order"), [("›", TOPICS), ("‹", [TOPICS[0], *reversed(TOPICS[1:])])])
def test_the_owner_can_go_through_all_topics_in_one_message(world: World, label: str, order: list[str]) -> None:
    topic(world, "Drafts")
    count = len(world.told)
    for name in order:
        assert world.looks()[0] == ("bold", name)
        assert f"{TOPICS.index(name) + 1} of 8" in world.labels() and world.labels()[-1] == "‹ Help"
        world.tap(label)
    assert world.looks()[0] == ("bold", "Drafts") and len(world.told) == count
    world.tap("‹ Help")
    assert world.told[-1] == FRONT and len(world.told) == count


@pytest.mark.parametrize(
    ("name", "label", "title"),
    [
        ("Drafts", "Who's waiting", "Nobody's waiting"),
        ("Memory", "Open memory", "Memory"),
        ("Stickers", "Your packs", "No sticker packs yet"),
        ("Alerts and tidying", "Who's waiting", "Nobody's waiting"),
    ],
)
def test_a_topic_opens_the_page_that_it_is_about(world: World, name: str, label: str, title: str) -> None:
    topic(world, name)
    count = len(world.told)
    world.tap(label)
    assert world.looks()[0] == ("bold", title) and len(world.told) == count


def test_each_page_fits_on_about_one_screen_of_a_phone(world: World) -> None:
    for name in TOPICS:
        text = topic(world, name)
        shown = [part for line in text.split("\n") for part in textwrap.wrap(line, WIDTH) or [""]]
        assert len(shown) <= HEIGHT, name


# --- the settings ---

OFF = "You can turn it on in the .env file."


def test_the_hours_and_the_number_of_messages_come_from_the_settings(give: Give) -> None:
    world = give()
    alerts = topic(world, "Alerts")
    assert "At 21:00 I send" in alerts and "Between 0:00 and 8:00 I only" in alerts
    assert "the last 200 messages" in topic(world, "Questions")
    world = give(DIGEST="19", NIGHT="22-7", MESSAGES_KEPT="150")
    alerts = topic(world, "Alerts")
    assert "At 19:00 I send" in alerts and "Between 22:00 and 7:00 I only" in alerts
    assert "the last 150 messages" in topic(world, "Questions")


def test_the_questions_say_how_to_stop_an_answer_and_to_start_fresh(world: World) -> None:
    questions = topic(world, "Questions")
    assert "you can see what I'm thinking, and you can stop me there" in questions and "send /clear" in questions


def test_nothing_is_shown_as_off_with_the_default_settings(world: World) -> None:
    assert not any("is off" in topic(world, name) for name in TOPICS)


def test_a_digest_or_a_night_that_is_off_is_shown_as_off(give: Give) -> None:
    world = give(DIGEST="off")
    alerts = topic(world, "Alerts")
    assert alerts.split("\n")[1] == f"The daily list of who's waiting is off. {OFF}"
    assert "I send you a short list" not in alerts and "Between 0:00 and 8:00" in alerts
    world = give(NIGHT="off")
    alerts = topic(world, "Alerts")
    assert alerts.split("\n")[1] == f"The quiet time at night is off. {OFF}"
    assert "Between" not in alerts and "At 21:00" in alerts


def test_a_double_tap_leaves_the_page_where_it_is(world: World) -> None:
    world.types("/help")
    message, data = world.button("Drafts")
    world.telegram.sounds.clear()
    world.press(message, data)
    world.press(message, data)
    world.settle()
    assert message in world.telegram.bot_chat and world.telegram.sounds == []
    assert world.telegram.bot_chat[message]["text"].startswith("Drafts\n")
