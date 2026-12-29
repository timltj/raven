"""Whether the owner can trust the app now, without a look at the log."""

import pytest

from raven.core.events import Why
from raven.telegram.api import TelegramRejectedError, TelegramUnknownError
from tests.raven.harness import MIRA, OWEN, Harness


def status(harness: Harness) -> str:
    """What the page says. It is the newest message, and there is only one."""
    harness.types("/status")
    return harness.told[-1]


def details(harness: Harness) -> str:
    status(harness)
    harness.tap("Details")
    return harness.told[-1]


def fails(harness: Harness, why: Why) -> None:
    harness.claude.will_fail(why)
    harness.writes(MIRA, "hi")
    harness.settle()
    harness.wait(5)


def test_it_says_all_good_and_what_that_rests_on(harness: Harness) -> None:
    assert status(harness) == (
        "All good\n\nTelegram: connected, can reply\nClaude: not asked since my last start\nWaiting for you: nobody"
    )
    harness.draft("yo")  # At 14:00, and Claude looks 5 seconds later.
    assert status(harness) == (
        "All good\n\nTelegram: connected, can reply\nClaude: last answer 14:00\nWaiting for you: 1 chat"
    )
    assert [part for _, part in harness.looks()] == ["All good", "Telegram", "Claude", "Waiting for you"]
    assert harness.labels()[-3:] == ["Who's waiting", "Details", "‹ Help"]
    harness.draft("yo", person=OWEN)
    harness.now += 24 * 3600
    assert "last answer 26 Dec, 14:00\nWaiting for you: 2 chats" in status(harness)


# --- each problem: its title, the reason, what happens to the drafts, what to do ---


def test_disconnected(harness: Harness) -> None:
    title = "I'm not connected to your chats"
    harness.connect(enabled=False)
    harness.settle()
    text = status(harness)
    assert text.startswith(f"{title}\n") and "no new drafts come" in text and "Chat Automation. Add this bot" in text
    assert "All good" not in text and harness.looks() == [("bold", title)]
    harness.telegram.fail["getBusinessConnection"] = TelegramRejectedError(400)  # Telegram doesn't know it any more.
    assert status(harness) == text


def test_no_right_to_reply(harness: Harness) -> None:
    harness.connect(can_reply=False, can_read_messages=True)
    harness.settle()
    text = status(harness)
    assert text.startswith("I can't send your drafts\nThe right to reply is off.")
    assert "Drafts still come, but without Send." in text and "allow this bot to reply" in text


@pytest.mark.parametrize(
    ("why", "title", "reason", "drafts", "to_do"),
    [
        (Why.PLAN_LIMIT, "Claude's limit is reached", "limit of your plan", "Drafts and answers wait", "by themselves"),
        (
            Why.TOKEN_REFUSED,
            "Claude doesn't accept the token or key",
            "token",
            "Drafts and answers wait",
            "Run claude setup-token",
        ),
    ],
)
def test_claude_does_not_work(harness: Harness, why: Why, title: str, reason: str, drafts: str, to_do: str) -> None:
    fails(harness, why)
    text = status(harness)
    assert text.startswith(f"{title}\n") and harness.looks()[0] == ("bold", title)
    assert reason in text and drafts in text and to_do in text and "Telegram:" not in text


def test_two_problems_are_both_there(harness: Harness) -> None:
    fails(harness, Why.TOKEN_REFUSED)
    harness.telegram.fail["getBusinessConnection"] = TelegramUnknownError("No clear answer")
    text = status(harness)
    assert text.startswith("I can't check the connection to your chats\nTelegram gave no clear answer.")
    assert "\n\nClaude doesn't accept the token or key\n" in text


def test_after_a_restart_it_does_not_say_all_good_before_claude_has_worked_again(harness: Harness) -> None:
    fails(harness, Why.SERVICE_DOWN)
    harness.start()
    text = status(harness)
    assert text.startswith("I don't know yet if Claude works again\n")
    assert "Before my last start: Claude's service doesn't work now." in text
    harness.wait(5 * 60)
    assert status(harness).startswith("All good\n")


# --- the details ---


def test_the_details_have_the_traces_and_the_last_error(harness: Harness) -> None:
    text = "Details\n\nTraces: on, and MLflow answers\nLast error: "
    assert details(harness) == f"{text}none"
    fails(harness, Why.UNUSABLE)
    harness.start()
    assert details(harness).startswith(f"{text}RUN-003 run_failed, 26 Dec, 14:00\n")
    harness.tap("‹ Status")
    assert harness.told[-1].startswith("All good\n")


def test_they_say_which_code_in_the_log_is_which_person(harness: Harness) -> None:
    harness.draft("yo")
    code = harness.events("card_shown")[0].split("chat=")[1].split()[0]
    assert details(harness).endswith(f"\n\nCodes in the log\n{code} Mira") and str(MIRA) not in code
    assert ("code", code) in harness.looks() and "Mira" not in "\n".join(harness.log)


def test_a_page_with_the_longest_names_fits_in_one_message(harness: Harness) -> None:
    for person in range(3000, 3025):
        harness.profiles[person] = ("🦓" * 64, "Testsurname")
        body = harness.message(person, person, text="hi")
        body["chat"]["username"] = "u" * 32
        harness.push("business_message", body)
    harness.settle()
    details(harness)
    assert "1/2" in harness.labels()
