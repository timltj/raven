"""`/clear`: the conversation starts anew, and the bot chat is as empty as it. No list says which messages there are, so these
tests look at what the owner still sees."""

from raven.conversation.conversation import FRESH
from raven.telegram.api import TelegramRejectedError
from tests.raven.cards.test_inbox import EVENING
from tests.raven.harness import MIRA, Harness

DAY = 24 * 3600


def seen(harness: Harness) -> list[str]:
    """All that is on the screen of the owner."""
    return [*harness.told, *harness.telegram.typed.values()]


def cleared(harness: Harness) -> list[list[int]]:
    return [params["message_ids"] for method, params in harness.telegram.calls if method == "deleteMessages"]


def test_all_of_the_chat_goes_whoever_wrote_it(harness: Harness) -> None:
    harness.types("one")
    harness.types("/settings")
    harness.go(EVENING)
    harness.types("two")
    assert len(seen(harness)) > 4
    harness.types("/clear")
    assert seen(harness) == [FRESH]


def test_a_draft_goes_from_the_screen_and_comes_back_from_the_inbox(harness: Harness) -> None:
    harness.draft("sure, 7")
    harness.types("/clear")
    assert seen(harness) == [f"{FRESH} 1 chat still waits: /inbox"]
    harness.wait(60)
    assert harness.cards() == []
    harness.types("/inbox")
    harness.tap("Mira")
    harness.tap("Send")
    assert harness.got() == ["sure, 7"]


def test_the_new_conversation_hears_that_the_draft_is_there(harness: Harness) -> None:
    harness.draft("sure, 7")
    harness.types("/clear")
    harness.types("hi")
    assert f"The owner has a card for chat {MIRA}: a draft." in harness.agent.sdk.prompts[-1]


def test_what_comes_after_it_stays(harness: Harness) -> None:
    for text in ("one", "/clear", "two"):
        harness.tell_bot(text)
    harness.settle()
    assert [*harness.telegram.typed.values()] == ["two"] and harness.told[0] == FRESH and len(harness.told) == 2


def test_an_answer_that_it_ends_does_not_come_into_the_empty_chat(harness: Harness) -> None:
    harness.agent.hold()
    harness.types("one")
    harness.types("/clear")
    harness.agent_goes_on()
    harness.wait(1)
    assert seen(harness) == [FRESH]


def test_the_chat_stays_as_long_as_the_conversation_does(harness: Harness) -> None:
    """What the owner sees is what Claude knows, also while the agent is away."""
    harness.types("one")
    harness.agent_stops()
    harness.types("/clear")
    assert "answer 1" in harness.told
    harness.agent.start()
    for _ in range(3):
        harness.wait(10)
    assert seen(harness) == [FRESH]


def test_a_message_that_telegram_does_not_delete_any_more_stays_and_all_newer_ones_go(harness: Harness) -> None:
    for number in range(70):
        harness.telegram.sent_at[harness.telegram.next_id()] = harness.now - number
    old = harness.types("OLD")
    harness.wait(2 * DAY)
    harness.types("new")
    harness.types("/clear")
    assert max(harness.telegram.typed) == old and "new" not in harness.telegram.typed.values()
    assert harness.told[-1] == FRESH and "answer 2" not in harness.told
    assert harness.bot.parts.app.now.clearing is None and len(cleared(harness)) < 20


def test_it_goes_on_after_too_many_calls_and_after_a_stop(harness: Harness) -> None:
    harness.types("one")
    harness.telegram.fail["deleteMessages"] = TelegramRejectedError(429)
    harness.types("/clear")
    assert "answer 1" in harness.told
    del harness.telegram.fail["deleteMessages"]
    harness.start()
    harness.wait(1)
    assert seen(harness) == [FRESH]
