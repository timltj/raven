"""Whether the owner can trust the app now, without a look at the log."""

import pytest

from raven.core.events import Why
from raven.telegram.api import TelegramRejected, TelegramUnknown
from tests.raven.world import CONNECTION, MIRA, OWEN, World


def status(world: World) -> str:
    """What the page says. It is the newest message, and there is only one."""
    world.types("/status")
    return world.told[-1]


def details(world: World) -> str:
    status(world)
    world.tap("Details")
    return world.told[-1]


def fails(world: World, why: Why) -> None:
    world.claude.will_fail(why)
    world.writes(MIRA, "hi")
    world.settle()
    world.wait(5)


def test_it_says_all_good_and_what_that_rests_on(world: World) -> None:
    assert status(world) == (
        "All good\n\nTelegram: connected, can reply\nClaude: not asked since my last start\nWaiting for you: nobody"
    )
    world.draft("yo")  # At 14:00, and Claude looks 5 seconds later.
    assert status(world) == (
        "All good\n\nTelegram: connected, can reply\nClaude: last answer 14:00\nWaiting for you: 1 chat"
    )
    assert [part for _, part in world.looks()] == ["All good", "Telegram", "Claude", "Waiting for you"]
    assert world.labels()[-3:] == ["Who's waiting", "Details", "‹ Help"]
    world.draft("yo", person=OWEN)
    world.now += 24 * 3600
    assert "last answer 26 Dec, 14:00\nWaiting for you: 2 chats" in status(world)


def test_only_one_status_is_there(world: World) -> None:
    status(world)
    status(world)
    assert len([text for text in world.told if text.startswith("All good")]) == 1


# --- each problem: its title, the reason, what happens to the drafts, what to do ---


def test_disconnected(world: World) -> None:
    title = "I'm not connected to your chats"
    world.connect(enabled=False)
    world.settle()
    text = status(world)
    assert text.startswith(f"{title}\n") and "no new drafts come" in text and "Chat Automation. Add this bot" in text
    assert "All good" not in text and world.looks() == [("bold", title)]
    world.telegram.fail["getBusinessConnection"] = TelegramRejected(400)  # Telegram doesn't know it any more.
    assert status(world) == text


def test_never_connected(new: World) -> None:
    new.pair()
    assert status(new).startswith("I'm not connected to your chats\n")


def test_no_right_to_reply(world: World) -> None:
    world.connect(can_reply=False, can_read_messages=True)
    world.settle()
    text = status(world)
    assert text.startswith("I can't send your drafts\nThe right to reply is off.")
    assert "Drafts still come, but without Send." in text and "allow this bot to reply" in text


def test_the_right_counts_as_telegram_knows_it_now(world: World) -> None:
    world.telegram.connections[CONNECTION]["rights"] = {}  # The update about it hasn't come.
    assert status(world).startswith("I can't send your drafts\n")


@pytest.mark.parametrize(
    ("why", "title", "reason", "drafts", "to_do"),
    [
        (Why.PLAN_LIMIT, "Claude's limit is reached", "limit of your plan", "Drafts and answers wait", "by themselves"),
        (
            Why.SERVICE_DOWN,
            "Claude's service doesn't work now",
            "service",
            "Drafts and answers wait",
            "come by themselves",
        ),
        (
            Why.TOKEN_REFUSED,
            "Claude doesn't accept the token or key",
            "token",
            "Drafts and answers wait",
            "Run claude setup-token",
        ),
    ],
)
def test_claude_does_not_work(world: World, why: Why, title: str, reason: str, drafts: str, to_do: str) -> None:
    fails(world, why)
    text = status(world)
    assert text.startswith(f"{title}\n") and world.looks()[0] == ("bold", title)
    assert reason in text and drafts in text and to_do in text and "Telegram:" not in text


def test_two_problems_are_both_there(world: World) -> None:
    fails(world, Why.TOKEN_REFUSED)
    world.telegram.fail["getBusinessConnection"] = TelegramUnknown("No clear answer")
    text = status(world)
    assert text.startswith("I can't check the connection to your chats\nTelegram gave no clear answer.")
    assert "\n\nClaude doesn't accept the token or key\n" in text


def test_after_a_restart_it_does_not_say_all_good_before_claude_has_worked_again(world: World) -> None:
    fails(world, Why.SERVICE_DOWN)
    world.start()
    text = status(world)
    assert text.startswith("I don't know yet if Claude works again\n")
    assert "Before my last start: Claude's service doesn't work now." in text
    world.wait(5 * 60)
    assert status(world).startswith("All good\n")


# --- the details ---


def test_the_details_have_the_traces_and_the_last_error(world: World) -> None:
    text = "Details\n\nTraces: on, and MLflow answers\nLast error: "
    assert details(world) == f"{text}none"
    fails(world, Why.UNUSABLE)
    world.start()
    assert details(world).startswith(f"{text}RUN-003 run_failed, 26 Dec, 14:00\n")
    world.tap("‹ Status")
    assert world.told[-1].startswith("All good\n")


def test_they_say_which_code_in_the_log_is_which_person(world: World) -> None:
    world.draft("yo")
    code = world.events("card_shown")[0].split("chat=")[1].split()[0]
    assert details(world).endswith(f"\n\nCodes in the log\n{code} Mira") and str(MIRA) not in code
    assert ("code", code) in world.looks() and "Mira" not in "\n".join(world.log)


def test_all_codes_are_there_in_pages_and_in_their_order(world: World) -> None:
    for person in range(3000, 3045):
        world.writes(person, "hi")
    world.settle()
    found, text = [], details(world)
    for page in ("1/3", "2/3", "3/3"):
        assert page in world.labels() and ("Traces" in text) == (page == "1/3")
        found += [line.split()[0] for line in text.split("Codes in the log\n")[1].splitlines()]
        if page != "3/3":
            world.tap("Next ›")
            text = world.told[-1]
    assert len(found) == 45 and found == sorted(found) and "Next ›" not in world.labels()


def test_a_page_with_the_longest_names_fits_in_one_message(world: World) -> None:
    for person in range(3000, 3025):
        world.profiles[person] = ("🦓" * 64, "Testsurname")
        body = world.message(person, person, text="hi")
        body["chat"]["username"] = "u" * 32
        world.push("business_message", body)
    world.settle()
    details(world)
    assert "1/2" in world.labels()
