"""No message goes out twice, whatever stops the app or whatever Telegram answers, and the owner hears what they must
check."""

from collections import Counter

import pytest

from raven.telegram.api import TelegramNotReached, TelegramRejected, TelegramUnknown
from tests.raven.cards import asks, card
from tests.raven.fake_telegram import Goes
from tests.raven.stop import Stop
from tests.raven.world import MIRA, World

LOST = TelegramUnknown("x")
PARTS = ["one", "two", "three"]
LONGEST = 18  # A send of three messages has fewer writes and fewer calls, with all that follows from it.


def notes(world: World) -> list[str]:
    return [
        text for text in world.cards() if "Look at the chat first" in text or "I can't tell if this arrived" in text
    ]


# --- an answer that nobody understands ---


@pytest.mark.parametrize("arrives", [True, False])
@pytest.mark.parametrize("reports", [True, False])
def test_after_an_unclear_answer_nothing_more_goes_out(world: World, arrives: bool, reports: bool) -> None:
    """Also if Telegram reports the message as an update, which proves that it arrived."""
    world.draft(*PARTS)
    send = world.button("Send")
    world.telegram.goes = [Goes(), Goes(arrives, LOST, reports=arrives and reports)]
    world.press(*send)
    world.settle()
    world.press(*send)
    world.start()
    world.settle()
    assert world.got() == (["one", "two"] if arrives else ["one"])
    assert len(notes(world)) == 1 and "Send" not in world.labels()
    assert (
        "I can't tell if this arrived:\n\ntwo" in notes(world)[0] and "This didn't go out:\n\nthree" in notes(world)[0]
    )
    assert "part=2 parts=3 why=no_answer" in world.events("send_unclear")[0]
    assert "Look at the chat" in world.telegram.toasts[0]


def test_after_an_unclear_answer_the_next_draft_knows_and_warns(world: World) -> None:
    world.draft("see you at 7")
    world.telegram.goes = [Goes(False, LOST)]
    world.tap("Send")
    world.draft("yes, 7", text="so? 7?")
    assert world.claude.requests[-1].data["maybe_sent"] == ["see you at 7"]
    assert notes(world) == world.cards() and world.cards()[0].endswith("yes, 7")
    world.tap("Send")
    assert world.got() == ["yes, 7"]
    world.draft("ok", text="great")
    assert "maybe_sent" not in world.claude.requests[-1].data and notes(world) == []


def test_a_draft_that_was_on_its_way_during_an_unclear_send_warns_too(world: World) -> None:
    world.draft("see you at 7")
    longer = card(world, MIRA, "see you at 7 then")
    world.telegram.goes = [Goes(True, LOST)]
    world.tap("Send")
    asks(world, longer, text="a bit longer")
    assert len(notes(world)) == 1 and notes(world)[0].endswith("see you at 7 then")


def test_a_reported_message_ends_the_doubt(world: World) -> None:
    world.draft("see you at 7")
    world.telegram.goes = [Goes(True, LOST, reports=True)]
    world.tap("Send")
    world.draft("yes", text="ok 7")
    assert "maybe_sent" not in world.claude.requests[-1].data and notes(world) == []
    assert ("owner, not their words", "see you at 7") in world.asked()


def test_the_owner_looked_at_the_chat_if_they_write_there(world: World) -> None:
    world.draft("see you at 7")
    world.telegram.goes = [Goes(False, LOST)]
    world.tap("Send")
    world.owner_writes(MIRA, "7 it is")
    world.settle()
    assert world.cards() == []
    world.draft("yes", text="ok 7")
    assert "maybe_sent" not in world.claude.requests[-1].data and notes(world) == []


# --- an answer that says no ---


@pytest.mark.parametrize(
    ("error", "says"),
    [
        (TelegramRejected(400), "Telegram refused it"),
        (TelegramRejected(403), "Telegram refused it"),
        (TelegramRejected(429), "wants a pause"),
        (TelegramNotReached("x"), "can't reach Telegram"),
    ],
)
def test_after_a_clear_no_the_card_stays_and_a_new_tap_sends(world: World, error: Exception, says: str) -> None:
    world.draft("one", "two")
    world.telegram.goes = [Goes(False, error)]
    world.tap("Send")
    assert world.got() == [] and says in world.telegram.toasts[0] and "nothing" in world.telegram.toasts[0]
    assert world.cards() == ["Draft for Mira\n\none\n\ntwo"] and world.events("send_rejected")
    world.tap("Send")
    assert world.got() == ["one", "two"] and world.telegram.toasts[-1] == "Sent."


def test_after_a_no_in_the_middle_only_the_rest_can_be_sent(world: World) -> None:
    world.draft(*PARTS)
    send = world.button("Send")
    world.telegram.goes = [Goes(), Goes(False, TelegramRejected(429))]
    world.press(*send)
    world.settle()
    assert world.got() == ["one"] and "1 of 3" in world.telegram.toasts[0]
    assert len(world.cards()) == 1 and "1 of 3" in world.cards()[0] and world.cards()[0].endswith("two\n\nthree")
    world.press(*send)
    world.settle()
    assert world.got() == ["one"]
    world.tap("Send")
    assert world.got() == PARTS and world.cards() == []


def test_an_error_code_that_nobody_knows_is_unclear(world: World) -> None:
    world.draft("yo")
    world.telegram.goes = [Goes(True, TelegramRejected(409))]
    world.tap("Send")
    assert len(notes(world)) == 1 and world.got() == ["yo"]


# --- Telegram reports what the app sent ---


def test_a_reported_message_changes_nothing(world: World) -> None:
    world.draft("one", "two")
    world.telegram.goes = [Goes(reports=True), Goes(reports=True)]
    world.tap("Send")
    world.push("business_message", world.telegram.people[MIRA][0])  # And once more, long after the answer.
    world.wait(60)
    history = (world.data / f"chats/{MIRA}/history.jsonl").read_text().splitlines()
    assert len(history) == 3 and all('"not_their_words":true' in line for line in history[1:])
    assert world.got() == ["one", "two"] and world.cards() == [] and len(world.claude.requests) == 1


# --- a stop between the tap and the end ---


def check(world: World) -> None:
    """What must be true after a stop at any moment of a send, once the app runs again."""
    got = world.got()
    assert max(Counter(got).values(), default=0) <= 1 and got == PARTS[: len(got)]
    if got:
        # All of it is out and the card is gone, or the owner is told. The app never offers to send again.
        assert "Send" not in world.labels()
        assert notes(world) or (got == PARTS and world.cards() == [])
        if notes(world):
            unsure = notes(world)[0].split("I can't tell if this arrived:\n\n")[1].split("\n\n")
            assert set(PARTS) - set(got) <= set(unsure)  # What isn't there is named.
    else:
        # Nothing went out: the card is there, or the owner is told.
        assert len(world.cards()) == 1 and ("Send" in world.labels() or notes(world))


@pytest.mark.parametrize("reports", [False, True])
@pytest.mark.parametrize("after", [False, True])
@pytest.mark.parametrize("nth", range(1, LONGEST))
@pytest.mark.parametrize("what", ["write", "call"])
def test_a_stop_at_any_moment_sends_nothing_twice(
    world: World, stop: Stop, what: str, nth: int, after: bool, reports: bool
) -> None:
    """Right before and right after each write to the disk and each call to Telegram."""
    world.draft(*PARTS)
    world.telegram.goes = [Goes(reports=reports)] * 3
    send = world.button("Send")
    world.press(*send)
    (stop.at_write if what == "write" else stop.at_call)(nth, after)
    world.settle()
    stop.restart()
    check(world)
    before = world.got()
    world.press(*send)  # They still see the old card on their phone, and tap again.
    world.settle()
    if before:
        assert world.got() == before
    else:
        assert world.got() in ([], PARTS)
    assert max(Counter(world.got()).values(), default=0) <= 1


@pytest.mark.parametrize("what", ["write", "call"])
def test_the_stops_above_cover_the_whole_send(world: World, stop: Stop, what: str) -> None:
    """If a send gets longer, raise `LONGEST`."""
    world.draft(*PARTS)
    world.press(*world.button("Send"))
    (stop.at_write if what == "write" else stop.at_call)(LONGEST, True)
    world.settle()
    assert world.got() == PARTS and not stop.happened


def test_a_full_disk_in_the_middle_is_like_a_stop(world: World, monkeypatch: pytest.MonkeyPatch) -> None:
    """The app goes on, but it couldn't write that the second message may go."""
    from raven.chats import chats
    from raven.core.files import write_whole

    def full(path: object, content: str) -> None:
        if '"tried":2' in content:
            raise OSError("full")
        write_whole(path, content)  # type: ignore[arg-type]

    world.draft(*PARTS)
    with monkeypatch.context() as patch:
        patch.setattr(chats, "write_whole", full)
        world.tap("Send")
    assert world.got() == ["one"] and len(notes(world)) == 1 and "Send" not in world.labels()


def test_an_answer_without_a_number_counts_as_unclear(world: World) -> None:
    world.expects_bugs = True
    world.draft("one", "two")
    world.telegram.answers_nonsense = True
    world.tap("Send")
    assert world.got() == ["one"] and len(notes(world)) == 1


def test_what_waits_for_claude_does_not_stop_a_send(world: World) -> None:
    world.draft("yo")
    world.agent.hold()
    world.agent.sdk.will("Which one?")
    world.replies("shorter")
    world.tap("Send")
    assert world.got() == ["yo"] and world.cards() == [] and "Which one?" not in world.told
    world.agent_goes_on()
    world.settle()
    assert world.told[-1] == "Which one?"


def test_what_goes_out_does_not_open_the_24_hours_again(world: World) -> None:
    """Only a message of the person does."""
    world.draft("one", "two")
    world.wait(23 * 3600)
    world.telegram.goes = [Goes(), Goes(False, TelegramRejected(429))]
    world.tap("Send")
    assert "Send" in world.labels()
    world.wait(3600)
    assert "Send" not in world.labels() and "24 hours" in world.cards()[0]
