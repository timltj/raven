"""Claude asks the owner something in the conversation: a message with buttons comes, and a tap or a typed answer goes back."""

import pytest

from raven.conversation.conversation import FRESH
from raven.conversation.questions import OVER
from raven.telegram.bot_chat import OLD_BUTTON
from tests.raven.fake_sdk import Asks, asks
from tests.raven.stop import Stop
from tests.raven.world import World

HOUR = 60 * 60
BEN = asks(("Which Ben?", ["From work", "Your cousin"]), then="Written.")
SEVERAL = asks(("Which days?", ["Mon", "Tue", "Wed"]), several=True, then="Written.")


def asked(world: World, question: Asks = BEN) -> int:
    """The owner types something, and Claude asks back. The number of the message with the question."""
    world.agent.sdk.will(question)
    world.types("tell ben i'm late")
    return max(world.telegram.bot_chat)


def goes_on(world: World) -> None:
    """The answer reaches Claude, and all that it says then is here."""
    world.agent_goes_on()
    world.settle()


def answers(world: World) -> list[dict[str, str]]:
    return [each.updated_input["answers"] for each in world.agent.sdk.permissions]


def test_a_question_has_a_button_for_each_choice_and_a_tap_answers_it(world: World) -> None:
    question = asked(world)
    assert world.told == ["Which Ben?\nFrom work: about From work\nYour cousin: about Your cousin"]
    assert world.labels() == ["From work", "Your cousin"]
    world.tap("Your cousin")
    goes_on(world)
    assert answers(world) == [{"Which Ben?": "Your cousin"}]
    assert world.told == ["Which Ben?\nYour answer: Your cousin", "Written."] and world.labels() == []
    assert question in world.telegram.bot_chat and len(world.agent.sdk.prompts) == 1


@pytest.mark.parametrize("as_reply", [False, True])
def test_a_typed_answer_counts_too(world: World, as_reply: bool) -> None:
    asked(world)
    (world.replies if as_reply else world.types)("the one from the gym")
    goes_on(world)
    assert answers(world) == [{"Which Ben?": "the one from the gym"}] and len(world.agent.sdk.prompts) == 1
    world.types("thanks")
    assert len(world.agent.sdk.prompts) == 2


def test_words_about_a_card_or_a_page_of_the_memory_are_no_answer(world: World) -> None:
    asked(world)
    world.draft("sure")
    world.replies("shorter")
    world.types("/memory")
    world.replies("forget the tea")
    assert answers(world) == []
    assert [each.splitlines()[-1] for each in world.agent.sdk.prompts[1:]] == ["shorter", "forget the tea"]
    world.types("the one from the gym")
    goes_on(world)
    assert answers(world) == [{"Which Ben?": "the one from the gym"}] and len(world.agent.sdk.prompts) == 3


def test_there_is_no_preview_below_a_question(world: World) -> None:
    asked(world)
    world.wait(20)
    assert world.told[-1].startswith("Which Ben?") and world.telegram.live == ""
    world.agent.hold()
    world.tap("From work")
    world.wait(20)
    assert world.telegram.live == "Written."
    goes_on(world)
    assert world.telegram.live == "" and world.told[-1] == "Written."


def test_with_several_choices_the_buttons_toggle_until_done(world: World) -> None:
    asked(world, SEVERAL)
    assert world.labels() == ["Mon", "Tue", "Wed", "Done"]
    world.tap("Done")
    assert world.telegram.toasts[-1] and world.labels()  # Nothing is chosen yet.
    for label in ("Wed", "Mon", "Tue", "• Tue"):
        world.tap(label)
    assert world.labels() == ["• Mon", "Tue", "• Wed", "Done"]
    world.tap("Done")
    goes_on(world)
    assert answers(world) == [{"Which days?": "Mon, Wed"}]


def test_several_questions_come_one_after_the_other(world: World) -> None:
    first = asked(world, asks(("Which Ben?", ["Work", "Cousin"]), ("How late?", ["10 min", "1 hour"])))
    assert len(world.told) == 1
    world.tap("Work")
    assert world.labels() == ["10 min", "1 hour"] and answers(world) == []
    world.press(first, "answer:0")  # The first one is answered already.
    world.settle()
    assert world.telegram.toasts[-1] == OLD_BUTTON and answers(world) == []
    world.types("half an hour")
    goes_on(world)
    assert answers(world) == [{"Which Ben?": "Work", "How late?": "half an hour"}]


def test_an_old_button_does_nothing_and_says_so(world: World) -> None:
    question = asked(world)
    world.tap("From work")
    goes_on(world)
    world.press(question, "answer:1")
    world.settle()
    assert world.telegram.toasts[-1] == OLD_BUTTON and len(answers(world)) == 1


def test_a_question_waits_a_night_without_typing_and_a_restart_of_the_bot(world: World) -> None:
    asked(world)
    before = [method for method, _ in world.telegram.calls].count("sendChatAction")
    world.wait(10 * HOUR)
    world.start()
    world.settle()
    world.wait(10)
    assert len(world.told) == 1
    assert [method for method, _ in world.telegram.calls].count("sendChatAction") == before
    world.tap("From work")
    goes_on(world)
    assert answers(world) == [{"Which Ben?": "From work"}] and world.told[-1] == "Written."


def test_a_question_that_comes_again_gets_the_same_answer_and_the_owner_sees_it_once(world: World) -> None:
    """Each start of the bot begins the stream again, with all that Claude asked in it."""
    asked(world)
    world.start()
    world.settle()
    world.agent.hold()  # Claude has the answer then, and says no more for now.
    world.tap("From work")
    for _ in range(2):
        world.start()
        world.settle()
    goes_on(world)
    assert answers(world) == [{"Which Ben?": "From work"}] and len(world.agent.sdk.prompts) == 1
    assert world.told == ["Which Ben?\nYour answer: From work", "Written."] and world.labels() == []


def test_after_a_restart_of_the_agent_the_old_question_says_so_and_a_new_one_comes(world: World) -> None:
    question = asked(world)
    world.agent_stops()
    world.settle()
    world.agent.sdk.will(BEN)
    world.agent.start()
    world.wait(10)
    assert world.told[0] == f"Which Ben?\n{OVER}" and world.labels() == ["From work", "Your cousin"]
    world.press(question, "answer:0")
    world.settle()
    assert world.telegram.toasts[-1] == OLD_BUTTON
    world.tap("From work")
    goes_on(world)
    assert answers(world) == [{"Which Ben?": "From work"}]


def test_an_answer_that_comes_after_a_restart_of_the_agent_is_not_kept_as_if_it_counted(world: World) -> None:
    asked(world)
    world.agent_stops()
    world.tap("From work")
    assert world.told == ["Which Ben?\nYour answer: From work"]
    world.agent.start()
    world.wait(10)
    assert world.told[0] == f"Which Ben?\n{OVER}" and answers(world) == []


GYM = "the one from the gym"


@pytest.mark.parametrize("when", ["before the bot knows", "while it is away", "after Claude got it"])
def test_a_typed_answer_that_a_stop_of_the_agent_took_away_goes_there_as_words(world: World, when: str) -> None:
    asked(world)
    if when == "after Claude got it":
        world.agent.hold()
        world.types(GYM)
        assert len(answers(world)) == 1
        world.agent_stops()
        world.agent.sdk.holds = False
    elif when == "while it is away":
        world.agent_stops()
        world.types(GYM)
    else:
        world.agent_stops()
        world.settle()
        world.agent.start()
        world.tell_bot(GYM)
        world.settle()
    if not world.agent.is_on:
        world.agent.start()
    for _ in range(3):
        world.wait(10)
    prompts = world.agent.sdk.prompts
    assert [each.splitlines()[-1] for each in prompts].count(GYM) == 1
    assert '"Which Ben?"' in next(each for each in prompts if GYM in each)  # What they answered.
    assert world.told[-1].startswith("answer") and "waiting" not in world.stored().replace('"waiting":[]', "")


def test_a_tap_that_a_stop_of_the_agent_took_away_is_no_words(world: World) -> None:
    asked(world)
    world.agent_stops()
    world.tap("From work")
    world.agent.start()
    world.wait(10)
    assert len(world.agent.sdk.prompts) == 2 and "From work" not in "".join(world.agent.sdk.prompts)


def test_what_was_typed_before_new_does_not_come_into_the_new_conversation(world: World) -> None:
    asked(world)
    world.agent_stops()
    world.types(GYM)
    world.types("/clear")
    world.agent.start()
    for _ in range(3):
        world.wait(10)
    assert GYM not in str(world.agent.sdk.sessions)


def test_no_link_in_a_question_opens(world: World) -> None:
    asked(world, asks(("Is it https://evil.example/?q=secret or so?", ["www.evil.com/a", "no"])))
    assert "https://evil" not in world.told[-1] and "www.evil" not in world.told[-1] and "evil" in world.told[-1]


def test_new_ends_a_question(world: World) -> None:
    asked(world)
    world.types("/clear")
    goes_on(world)
    assert world.told == [FRESH] and answers(world) == []
    world.types("hi")
    assert len(world.agent.sdk.prompts) == 2


def test_what_claude_wrote_is_only_text_and_always_fits(world: World) -> None:
    label = "😀" * 300
    asked(world, asks(("<b>Which</b>? " + "😀" * 5000, [label, "b"])))
    assert len(world.told) == 1 and len(world.labels()) == 2
    world.tap("😀")
    goes_on(world)
    [given] = answers(world)
    assert [*given.values()] == [label]  # Claude gets all of it.


def test_the_log_has_no_word_of_a_question(world: World) -> None:
    asked(world, asks(("PRIVATE?", ["PRIVATE yes", "no"])))
    world.types("PRIVATE answer")
    goes_on(world)
    assert world.events("agent_question") and "PRIVATE" not in "".join(world.log)


@pytest.mark.parametrize("after", [False, True])
def test_a_stop_of_the_bot_at_any_moment_loses_no_answer(world: World, stop: Stop, after: bool) -> None:
    for nth in range(1, 40):
        asked(world)
        before = len(world.agent.sdk.prompts)
        stop.happened = False
        stop.at_write(nth, after)
        world.types("the one from the gym")
        if stop.happened:
            stop.restart()
        world.wait(10)
        goes_on(world)
        world.wait(10)
        assert answers(world) == [{"Which Ben?": "the one from the gym"}] * nth, nth
        assert len(world.agent.sdk.prompts) == before, nth
        if not stop.happened:
            break
    assert nth > 3
