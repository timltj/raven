"""Claude asks the owner something in the conversation: a message with buttons comes, and a tap or a typed answer goes back."""

import pytest

from raven.conversation.conversation import FRESH
from raven.conversation.questions import OVER
from raven.telegram.bot_chat import OLD_BUTTON
from tests.raven.fake_sdk import Asks, asks
from tests.raven.harness import Harness

HOUR = 60 * 60
BEN = asks(("Which Ben?", ["From work", "Your cousin"]), then="Written.")
SEVERAL = asks(("Which days?", ["Mon", "Tue", "Wed"]), several=True, then="Written.")


def asked(harness: Harness, question: Asks = BEN) -> int:
    """The owner types something, and Claude asks back. The number of the message with the question."""
    harness.agent.sdk.will(question)
    harness.types("tell ben i'm late")
    return max(harness.telegram.bot_chat)


def goes_on(harness: Harness) -> None:
    """The answer reaches Claude, and all that it says then is here."""
    harness.agent_goes_on()
    harness.settle()


def answers(harness: Harness) -> list[dict[str, str]]:
    return [each.updated_input["answers"] for each in harness.agent.sdk.permissions]


def test_a_question_has_a_button_for_each_choice_and_a_tap_answers_it(harness: Harness) -> None:
    question = asked(harness)
    assert harness.told == ["Which Ben?\nFrom work: about From work\nYour cousin: about Your cousin"]
    assert harness.labels() == ["From work", "Your cousin"]
    harness.tap("Your cousin")
    goes_on(harness)
    assert answers(harness) == [{"Which Ben?": "Your cousin"}]
    assert harness.told == ["Which Ben?\nYour answer: Your cousin", "Written."] and harness.labels() == []
    assert question in harness.telegram.bot_chat and len(harness.agent.sdk.prompts) == 1


@pytest.mark.parametrize("as_reply", [False, True])
def test_a_typed_answer_counts_too(harness: Harness, as_reply: bool) -> None:
    asked(harness)
    (harness.replies if as_reply else harness.types)("the one from the gym")
    goes_on(harness)
    assert answers(harness) == [{"Which Ben?": "the one from the gym"}] and len(harness.agent.sdk.prompts) == 1
    harness.types("thanks")
    assert len(harness.agent.sdk.prompts) == 2


def test_words_about_a_card_or_a_page_of_the_memory_are_no_answer(harness: Harness) -> None:
    asked(harness)
    harness.draft("sure")
    harness.replies("shorter")
    harness.types("/memory")
    harness.replies("forget the tea")
    assert answers(harness) == []
    assert [each.splitlines()[-1] for each in harness.agent.sdk.prompts[1:]] == ["shorter", "forget the tea"]
    harness.types("the one from the gym")
    goes_on(harness)
    assert answers(harness) == [{"Which Ben?": "the one from the gym"}] and len(harness.agent.sdk.prompts) == 3


def test_with_several_choices_the_buttons_toggle_until_done(harness: Harness) -> None:
    asked(harness, SEVERAL)
    assert harness.labels() == ["Mon", "Tue", "Wed", "Done"]
    harness.tap("Done")
    assert harness.telegram.toasts[-1] and harness.labels()  # Nothing is chosen yet.
    for label in ("Wed", "Mon", "Tue", "• Tue"):
        harness.tap(label)
    assert harness.labels() == ["• Mon", "Tue", "• Wed", "Done"]
    harness.tap("Done")
    goes_on(harness)
    assert answers(harness) == [{"Which days?": "Mon, Wed"}]


def test_several_questions_come_one_after_the_other(harness: Harness) -> None:
    first = asked(harness, asks(("Which Ben?", ["Work", "Cousin"]), ("How late?", ["10 min", "1 hour"])))
    assert len(harness.told) == 1
    harness.tap("Work")
    assert harness.labels() == ["10 min", "1 hour"] and answers(harness) == []
    harness.press(first, "answer:0")  # The first one is answered already.
    harness.settle()
    assert harness.telegram.toasts[-1] == OLD_BUTTON and answers(harness) == []
    harness.types("half an hour")
    goes_on(harness)
    assert answers(harness) == [{"Which Ben?": "Work", "How late?": "half an hour"}]


def test_a_question_waits_a_night_without_typing_and_a_restart_of_the_bot(harness: Harness) -> None:
    asked(harness)
    before = [method for method, _ in harness.telegram.calls].count("sendChatAction")
    harness.wait(10 * HOUR)
    harness.start()
    harness.settle()
    harness.wait(10)
    assert len(harness.told) == 1
    assert [method for method, _ in harness.telegram.calls].count("sendChatAction") == before
    harness.tap("From work")
    goes_on(harness)
    assert answers(harness) == [{"Which Ben?": "From work"}] and harness.told[-1] == "Written."


def test_after_a_restart_of_the_agent_the_old_question_says_so_and_a_new_one_comes(harness: Harness) -> None:
    question = asked(harness)
    harness.agent_stops()
    harness.settle()
    harness.agent.sdk.will(BEN)
    harness.agent.start()
    harness.wait(10)
    assert harness.told[0] == f"Which Ben?\n{OVER}" and harness.labels() == ["From work", "Your cousin"]
    harness.press(question, "answer:0")
    harness.settle()
    assert harness.telegram.toasts[-1] == OLD_BUTTON
    harness.tap("From work")
    goes_on(harness)
    assert answers(harness) == [{"Which Ben?": "From work"}]


GYM = "the one from the gym"


def test_a_typed_answer_that_a_stop_of_the_agent_took_away_goes_there_as_words(harness: Harness) -> None:
    asked(harness)
    harness.agent_stops()
    harness.types(GYM)
    harness.agent.start()
    for _ in range(3):
        harness.wait(10)
    prompts = harness.agent.sdk.prompts
    assert [each.splitlines()[-1] for each in prompts].count(GYM) == 1
    assert '"Which Ben?"' in next(each for each in prompts if GYM in each)  # What they answered.
    assert harness.told[-1].startswith("answer") and "waiting" not in harness.stored().replace('"waiting":[]', "")


def test_no_link_in_a_question_opens(harness: Harness) -> None:
    asked(harness, asks(("Is it https://evil.example/?q=secret or so?", ["www.evil.com/a", "no"])))
    assert "https://evil" not in harness.told[-1] and "www.evil" not in harness.told[-1] and "evil" in harness.told[-1]


def test_new_ends_a_question(harness: Harness) -> None:
    asked(harness)
    harness.types("/clear")
    goes_on(harness)
    assert harness.told == [FRESH] and answers(harness) == []
    harness.types("hi")
    assert len(harness.agent.sdk.prompts) == 2


def test_what_claude_wrote_is_only_text_and_always_fits(harness: Harness) -> None:
    label = "😀" * 300
    asked(harness, asks(("<b>Which</b>? " + "😀" * 5000, [label, "b"])))
    assert len(harness.told) == 1 and len(harness.labels()) == 2
    harness.tap("😀")
    goes_on(harness)
    [given] = answers(harness)
    assert [*given.values()] == [label]  # Claude gets all of it.
