"""From a message to a card, and what happens if the chat changes meanwhile."""

import json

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


def test_an_old_dismiss_does_not_take_a_newer_card_away(world: World) -> None:
    world.draft("one")
    old = world.button("Dismiss")
    world.draft("two", text="hello?")
    world.press(*old)
    world.settle()
    assert world.cards() == ["Draft for Mira\n\ntwo"]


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


def test_a_draft_that_telegram_never_takes_does_not_stop_the_others(world: World) -> None:
    world.telegram.fail["sendMessage"] = TelegramRejected(400)
    world.draft("bad")
    del world.telegram.fail["sendMessage"]
    world.draft("good", person=OWEN)
    assert world.cards("Owen") and world.events("card_refused")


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
