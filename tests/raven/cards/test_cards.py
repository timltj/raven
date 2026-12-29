"""From a message to a card, and what happens if the chat changes meanwhile."""

import json

import pytest

from raven.cards.card_text import SERIOUS
from raven.core.events import Why
from raven.telegram.api import TelegramRejected
from tests.raven.world import MIRA, MIRA_TWO, OWEN, World


def test_several_quick_messages_give_one_draft(world: World) -> None:
    world.claude.will("pretty good haha", "u?")
    world.writes(MIRA, "yo")
    world.settle()
    world.wait(3)
    world.writes(MIRA, "how was ur day")
    world.settle()
    world.wait(4)
    assert world.claude.requests == []  # She may still be writing.
    world.wait(1)
    assert world.asked() == [("person", "yo"), ("person", "how was ur day")]
    assert world.cards() == ["Draft for Mira\n\npretty good haha\n\nu?"]
    world.wait(3600)
    assert len(world.claude.requests) == 1


def test_a_question_has_a_card_of_its_own_and_a_serious_message_has_a_marked_draft(world: World) -> None:
    world.claude.will_ask("Are you free on Saturday?")
    world.writes(MIRA, "dinner on sat?")
    world.settle()
    world.wait(5)
    assert world.cards()[0].startswith("Question about Mira\nAre you free on Saturday?")
    world.claude.will("oh no, so sorry", serious=True)
    world.writes(OWEN, "my dog died")
    world.settle()
    world.wait(5)
    assert world.cards("Owen") == [f"Draft for Owen\n\n{SERIOUS.text}\n\noh no, so sorry"]
    world.tap("Send")
    assert world.got(OWEN) == ["oh no, so sorry"]


def test_dismiss_takes_the_card_away_until_the_person_writes_again(world: World) -> None:
    world.draft("yo")
    world.tap("Dismiss")
    assert world.cards() == [] and world.got() == [] and world.agent.sdk.prompts == []
    world.types("/inbox")
    assert "Mira" not in world.labels()
    world.start()
    world.wait(60)
    assert world.cards() == []
    world.draft("hey", text="u there?")
    assert world.cards() == ["Draft for Mira\n\nhey"]


@pytest.mark.parametrize("kind", ["question", "declined", "reaction"])
def test_each_kind_of_card_can_be_dismissed(world: World, kind: str) -> None:
    number = world.writes(MIRA, "hi")["message_id"]
    if kind == "question":
        world.claude.will_ask("Are you free?")
    elif kind == "declined":
        world.claude.will_fail(Why.DECLINED)
    else:
        world.claude.will(reaction="❤", react_to=number)
    world.settle()
    world.wait(5)
    assert len(world.cards()) == 1
    world.tap("Dismiss")
    assert world.cards() == []


def test_an_old_dismiss_does_not_take_a_newer_card_away(world: World) -> None:
    world.draft("one")
    old = world.button("Dismiss")
    world.draft("two", text="hello?")
    world.press(*old)
    world.settle()
    assert world.cards() == ["Draft for Mira\n\ntwo"]


def test_the_conversation_hears_of_a_dismissed_card(world: World) -> None:
    world.draft("yo")
    world.tap("Dismiss")
    world.types("hi")
    assert f"The owner dismissed the card for chat {MIRA}." in world.agent.sdk.prompts[-1]


def test_no_card_comes_if_no_reply_is_needed_and_the_old_one_goes(world: World) -> None:
    world.draft("yo")
    world.claude.will_see_no_need_to_reply()
    world.writes(MIRA, "ok nvm")
    world.settle()
    world.wait(5)
    assert world.cards() == [] and world.events("no_reply_needed")


def test_a_new_message_replaces_the_card_without_a_second_sound(world: World) -> None:
    world.draft("one")
    first = world.told[-1]
    world.draft("two", text="hello?")
    assert world.cards() == ["Draft for Mira\n\ntwo"]
    assert [sound for sound in world.telegram.sounds if "Draft for" in sound] == [first]


def test_a_card_goes_when_the_owner_answers_the_person_themselves(world: World) -> None:
    world.draft("yo")
    world.owner_writes(MIRA, "hey")
    world.settle()
    world.wait(60)
    assert world.cards() == [] and len(world.claude.requests) == 1


def test_a_result_for_a_chat_with_a_new_message_is_dropped(world: World) -> None:
    world.claude.hold()
    world.draft("old answer")
    world.writes(MIRA, "wait, something else")
    world.settle()
    world.claude.will("new answer")
    world.claude.release()
    world.settle()
    assert world.cards() == [] and world.events("result_dropped")
    world.wait(5)
    assert world.cards() == ["Draft for Mira\n\nnew answer"]


@pytest.mark.parametrize("change", ["edit", "delete", "owner"])
def test_a_result_is_dropped_after_each_other_change_too(world: World, change: str) -> None:
    first, second = world.writes(MIRA, "seven?"), world.writes(MIRA, "ok?")
    world.settle()
    world.claude.hold()
    world.claude.will("sure, seven")
    world.wait(5)
    if change == "edit":
        world.edits(first, "eight?")
    elif change == "delete":
        world.deletes(second)
    else:
        world.owner_writes(MIRA, "cannot")
    world.settle()
    world.claude.release()
    world.settle()
    assert world.cards() == []


def test_a_result_for_a_chat_that_is_gone_brings_nothing_back(world: World) -> None:
    body = world.writes(MIRA, "seven?")
    world.settle()
    world.claude.hold()
    world.wait(5)
    world.deletes(body)
    world.settle()
    world.claude.release()
    world.settle()
    assert world.cards() == [] and list((world.data / "chats").iterdir()) == []


def test_a_card_survives_a_stop_before_telegram_got_it(world: World) -> None:
    world.telegram.fail["sendMessage"] = OSError()
    world.draft("yo")
    assert world.cards() == []
    del world.telegram.fail["sendMessage"]
    world.start()
    world.settle()
    assert world.cards() == ["Draft for Mira\n\nyo"] and len(world.claude.requests) == 1


def test_two_people_with_the_same_name_can_be_told_apart(world: World) -> None:
    world.draft("yo")
    world.draft("hey", person=MIRA_TWO)
    assert world.own_part().startswith(f"Draft for Mira (…{str(MIRA_TWO)[-2:]})")


def test_a_run_that_fails_is_tried_again_and_then_the_owner_hears_it(world: World) -> None:
    world.claude.will_fail(Why.UNUSABLE, times=3)
    world.writes(MIRA, "hi")
    world.settle()
    for _ in range(4):
        world.wait(60)
    assert len(world.claude.requests) == 3 and "I tried 3 times" in world.cards()[0]
    world.draft("better now", text="hello?")
    assert world.cards() == ["Draft for Mira\n\nbetter now"]


@pytest.mark.parametrize(
    "answer",
    [
        {"kind": "draft", "bubbles": [{"text": " ", "reply_to": 0}]},
        {"kind": "draft", "bubbles": ["yo"]},
        "PRIVATE",
    ],
)
def test_an_answer_that_does_not_fit_is_a_failure(world: World, answer: dict[str, object] | str) -> None:
    world.claude.results.append(answer)
    world.writes(MIRA, "hi")
    world.settle()
    world.wait(5)
    assert world.cards() == [] and world.events("run_failed")[0].split()[2:4] == ["ERROR", "[RUN-003]"]
    world.wait(60)
    assert len(world.cards()) == 1


def test_a_plan_limit_costs_no_try_and_the_work_comes_back(world: World) -> None:
    world.claude.will_fail(Why.PLAN_LIMIT, times=5)
    world.writes(MIRA, "hi")
    world.settle()
    for _ in range(6):
        world.wait(5 * 60)
    assert len(world.cards()) == 1 and world.cards()[0].startswith("Draft for Mira")


def test_a_draft_that_telegram_never_takes_does_not_stop_the_others(world: World) -> None:
    world.telegram.fail["sendMessage"] = TelegramRejected(400)
    world.draft("bad")
    del world.telegram.fail["sendMessage"]
    world.draft("good", person=OWEN)
    assert world.cards("Owen") and world.events("card_refused")


def test_a_run_that_failed_too_late_leaves_no_card_and_holds_up_no_reply(world: World) -> None:
    """The chat changed during the run, so it is due anyway."""
    world.claude.hold()
    world.claude.will_fail(Why.DECLINED)
    world.writes(MIRA, "yo")
    world.settle()
    world.wait(5)
    world.writes(MIRA, "how was ur day")
    world.settle()
    world.claude.release()
    world.settle()
    assert world.cards() == [] and world.events("result_dropped") and not world.events("run_waits")
    world.wait(5)
    assert world.cards() == ["Draft for Mira\n\ndraft 2"]


def test_a_card_with_key_points_of_an_older_raven_stays_and_can_be_answered(world: World) -> None:
    world.claude.will_ask("- She is sad\n- Ask how she is")
    world.writes(MIRA, "my dog died")
    world.settle()
    world.wait(5)
    [path] = world.data.glob(f"chats/{MIRA}/state.json")
    state = json.loads(path.read_text())
    state["card"]["shows"] = "key_points"
    path.write_text(json.dumps(state))
    world.start()
    world.types("/inbox")
    world.tap("Mira")
    assert "- She is sad\n- Ask how she is" in world.cards()[0]
