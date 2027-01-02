"""No message goes out twice, whatever stops the app or whatever Telegram answers, and the owner hears what they must
check."""

from collections import Counter
from pathlib import Path

import pytest

from raven.telegram.api import TelegramNotReachedError, TelegramRejectedError, TelegramUnknownError
from tests.raven.crash import Crash
from tests.raven.fake_telegram import Goes
from tests.raven.harness import MIRA, Harness, Stopped

LOST = TelegramUnknownError("x")
PARTS = ["one", "two", "three"]


def notes(harness: Harness) -> list[str]:
    return [
        text for text in harness.cards() if "Look at the chat first" in text or "I can't tell if this arrived" in text
    ]


# --- an answer that nobody understands ---


@pytest.mark.parametrize("arrives", [True, False])
def test_after_an_unclear_answer_nothing_more_goes_out(harness: Harness, arrives: bool) -> None:
    harness.draft(*PARTS)
    send = harness.button("Send")
    harness.telegram.goes = [Goes(), Goes(arrives, LOST)]
    harness.press(*send)
    harness.settle()
    harness.press(*send)
    harness.start()
    harness.settle()
    assert harness.got() == (["one", "two"] if arrives else ["one"])
    assert len(notes(harness)) == 1 and "Send" not in harness.labels()
    assert (
        "I can't tell if this arrived:\n\ntwo" in notes(harness)[0]
        and "This didn't go out:\n\nthree" in notes(harness)[0]
    )
    assert "part=2 parts=3 why=no_answer" in harness.events("send_unclear")[0]
    assert "Look at the chat" in harness.telegram.toasts[0]


def test_after_an_unclear_answer_the_next_draft_knows_and_warns(harness: Harness) -> None:
    harness.draft("see you at 7")
    harness.telegram.goes = [Goes(False, LOST)]
    harness.tap("Send")
    harness.draft("yes, 7", text="so? 7?")
    assert harness.claude.requests[-1].data["maybe_sent"] == ["see you at 7"]
    assert notes(harness) == harness.cards() and harness.cards()[0].endswith("yes, 7")
    harness.tap("Send")
    assert harness.got() == ["yes, 7"]
    harness.draft("ok", text="great")
    assert "maybe_sent" not in harness.claude.requests[-1].data and notes(harness) == []


def test_a_reported_message_ends_the_doubt(harness: Harness) -> None:
    harness.draft("see you at 7")
    harness.telegram.goes = [Goes(True, LOST, reports=True)]
    harness.tap("Send")
    harness.draft("yes", text="ok 7")
    assert "maybe_sent" not in harness.claude.requests[-1].data and notes(harness) == []
    assert ("owner, not their words", "see you at 7") in harness.asked()


def test_the_owner_looked_at_the_chat_if_they_write_there(harness: Harness) -> None:
    harness.draft("see you at 7")
    harness.telegram.goes = [Goes(False, LOST)]
    harness.tap("Send")
    harness.owner_writes(MIRA, "7 it is")
    harness.settle()
    assert harness.cards() == []
    harness.draft("yes", text="ok 7")
    assert "maybe_sent" not in harness.claude.requests[-1].data and notes(harness) == []


# --- an answer that says no ---


@pytest.mark.parametrize(
    ("error", "says"),
    [
        (TelegramRejectedError(400), "Telegram refused it"),
        (TelegramRejectedError(429), "wants a pause"),
        (TelegramNotReachedError("x"), "can't reach Telegram"),
    ],
)
def test_after_a_clear_no_the_card_stays_and_a_new_tap_sends(harness: Harness, error: Exception, says: str) -> None:
    harness.draft("one", "two")
    harness.telegram.goes = [Goes(False, error)]
    harness.tap("Send")
    assert harness.got() == [] and says in harness.telegram.toasts[0] and "nothing" in harness.telegram.toasts[0]
    assert harness.cards() == ["Draft for Mira\n\none\n\ntwo"] and harness.events("send_rejected")
    harness.tap("Send")
    assert harness.got() == ["one", "two"] and harness.telegram.toasts[-1] == "Sent."


def test_after_a_no_in_the_middle_only_the_rest_can_be_sent(harness: Harness) -> None:
    harness.draft(*PARTS)
    send = harness.button("Send")
    harness.telegram.goes = [Goes(), Goes(False, TelegramRejectedError(429))]
    harness.press(*send)
    harness.settle()
    assert harness.got() == ["one"] and "1 of 3" in harness.telegram.toasts[0]
    assert len(harness.cards()) == 1 and "1 of 3" in harness.cards()[0] and harness.cards()[0].endswith("two\n\nthree")
    harness.press(*send)
    harness.settle()
    assert harness.got() == ["one"]
    harness.tap("Send")
    assert harness.got() == PARTS and harness.cards() == []


def test_an_error_code_that_nobody_knows_is_unclear(harness: Harness) -> None:
    harness.draft("yo")
    harness.telegram.goes = [Goes(True, TelegramRejectedError(409))]
    harness.tap("Send")
    assert len(notes(harness)) == 1 and harness.got() == ["yo"]


# --- an urgent chat at night ---


def urgent_draft(harness: Harness, *bubbles: str, text: str) -> None:
    harness.claude.will(*bubbles, urgent=True)
    harness.writes(MIRA, text)
    harness.settle()
    harness.wait(5)


def is_urgent_in_the_inbox(harness: Harness) -> bool:
    harness.types("/inbox")
    return any(label.startswith("Urgent: Mira") for label in harness.labels())


def test_the_rest_of_an_urgent_draft_is_urgent_too(harness: Harness) -> None:
    """So the inbox still says it, and the chat doesn't ring a second time at night."""
    harness.go("2026-12-27 00:00")
    urgent_draft(harness, "one", "two", text="im locked out")
    harness.telegram.goes = [Goes(), Goes(False, TelegramRejectedError(429))]
    harness.tap("Send")
    assert harness.got() == ["one"]
    assert is_urgent_in_the_inbox(harness)
    harness.telegram.sounds.clear()
    urgent_draft(harness, "omw", text="hello??")
    assert harness.cards()[0].endswith("omw") and harness.telegram.sounds == []


@pytest.mark.parametrize("error", [LOST, Stopped()], ids=["unclear answer", "stop"])
def test_an_urgent_chat_stays_urgent_after_an_unclear_send(harness: Harness, error: BaseException) -> None:
    harness.go("2026-12-27 00:00")
    urgent_draft(harness, "omw", text="im locked out")
    harness.telegram.goes = [Goes(True, error)]
    harness.tap("Send")
    harness.start()
    harness.settle()
    assert len(notes(harness)) == 1 and harness.got() == ["omw"]
    assert is_urgent_in_the_inbox(harness)
    harness.telegram.sounds.clear()
    for text in ("hello??", "are u there"):  # Only the first one rings.
        urgent_draft(harness, "2 min", text=text)
    assert len(harness.telegram.sounds) == 1 and harness.telegram.sounds[0].endswith("2 min")
    assert harness.got() == ["omw"]


# --- Telegram reports what the app sent ---


def test_a_reported_message_changes_nothing(harness: Harness) -> None:
    harness.draft("one", "two")
    harness.telegram.goes = [Goes(reports=True), Goes(reports=True)]
    harness.tap("Send")
    harness.push("business_message", harness.telegram.people[MIRA][0])  # And once more, long after the answer.
    harness.wait(60)
    history = (harness.data / f"chats/{MIRA}/history.jsonl").read_text().splitlines()
    assert len(history) == 3 and all('"not_their_words":true' in line for line in history[1:])
    assert harness.got() == ["one", "two"] and harness.cards() == [] and len(harness.claude.requests) == 1


# --- a stop between the tap and the end ---


def check(harness: Harness) -> None:
    """What must be true after a stop at any moment of a send, once the app runs again."""
    got = harness.got()
    assert max(Counter(got).values(), default=0) <= 1 and got == PARTS[: len(got)]
    if got:
        # All of it is out and the card is gone, or the owner is told. The app never offers to send again.
        assert "Send" not in harness.labels()
        assert notes(harness) or (got == PARTS and harness.cards() == [])
        if notes(harness):
            unsure = notes(harness)[0].split("I can't tell if this arrived:\n\n")[1].split("\n\n")
            assert set(PARTS) - set(got) <= set(unsure)  # What isn't there is named.
    else:
        # Nothing went out: the card is there, or the owner is told.
        assert len(harness.cards()) == 1 and ("Send" in harness.labels() or notes(harness))


def test_a_stop_at_any_moment_sends_nothing_twice(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Right before and right after each write to the disk and each call to Telegram, from the tap to the end."""
    for nth in range(1, 100):
        harness = Harness(tmp_path / str(nth)).ready()
        harness.draft(*PARTS)
        send = harness.button("Send")
        harness.press(*send)
        with monkeypatch.context() as patch:
            stop = Crash(harness, patch)
            stop.at_moment(nth)
            harness.settle()
            stop.restart()
            check(harness)
            before = harness.got()
            harness.press(*send)  # They still see the old card on their phone, and tap again.
            harness.settle()
        harness.agent.stop()
        assert harness.got() == before if before else harness.got() in ([], PARTS), nth
        assert harness.not_tapped() == [], nth
        if not stop.happened:
            assert before == PARTS and nth > 4 * len(PARTS)  # Each message has a write and a call of its own.
            return
    pytest.fail("the send never ends")


def test_a_full_disk_in_the_middle_is_like_a_stop(harness: Harness, monkeypatch: pytest.MonkeyPatch) -> None:
    """The app goes on, but it couldn't write that the second message may go."""
    from raven.chats import store
    from raven.core.storage import write_whole

    def full(path: object, content: str) -> None:
        if '"tried":2' in content:
            raise OSError("full")
        write_whole(path, content)  # type: ignore[arg-type]

    harness.draft(*PARTS)
    with monkeypatch.context() as patch:
        patch.setattr(store, "write_whole", full)
        harness.tap("Send")
    assert harness.got() == ["one"] and len(notes(harness)) == 1 and "Send" not in harness.labels()


def test_an_answer_without_a_number_counts_as_unclear(harness: Harness) -> None:
    harness.expects_bugs = True
    harness.draft("one", "two")
    harness.telegram.answers_nonsense = True
    harness.tap("Send")
    assert harness.got() == ["one"] and len(notes(harness)) == 1
