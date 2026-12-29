"""From a message to a card, and what happens if the chat changes meanwhile."""

import json

from raven.core.events import Why
from raven.telegram.api import TelegramRejectedError
from tests.raven.harness import MIRA, MIRA_TWO, OWEN, Harness


def test_several_quick_messages_give_one_draft(harness: Harness) -> None:
    harness.claude.will("pretty good haha", "u?")
    harness.writes(MIRA, "yo")
    harness.settle()
    harness.wait(3)
    harness.writes(MIRA, "how was ur day")
    harness.settle()
    harness.wait(4)
    assert harness.claude.requests == []  # She may still be writing.
    harness.wait(1)
    assert harness.asked() == [("person", "yo"), ("person", "how was ur day")]
    assert harness.cards() == ["Draft for Mira\n\npretty good haha\n\nu?"]
    harness.wait(3600)
    assert len(harness.claude.requests) == 1


def test_dismiss_takes_the_card_away_until_the_person_writes_again(harness: Harness) -> None:
    harness.draft("yo")
    harness.tap("Dismiss")
    assert harness.cards() == [] and harness.got() == [] and harness.agent.sdk.prompts == []
    harness.types("/inbox")
    assert "Mira" not in harness.labels()
    harness.start()
    harness.wait(60)
    assert harness.cards() == []
    harness.draft("hey", text="u there?")
    assert harness.cards() == ["Draft for Mira\n\nhey"]


def test_an_old_dismiss_does_not_take_a_newer_card_away(harness: Harness) -> None:
    harness.draft("one")
    old = harness.button("Dismiss")
    harness.draft("two", text="hello?")
    harness.press(*old)
    harness.settle()
    assert harness.cards() == ["Draft for Mira\n\ntwo"]


def test_no_card_comes_if_no_reply_is_needed_and_the_old_one_goes(harness: Harness) -> None:
    harness.draft("yo")
    harness.claude.will_see_no_need_to_reply()
    harness.writes(MIRA, "ok nvm")
    harness.settle()
    harness.wait(5)
    assert harness.cards() == [] and harness.events("no_reply_needed")


def test_a_new_message_replaces_the_card_without_a_second_sound(harness: Harness) -> None:
    harness.draft("one")
    first = harness.told[-1]
    harness.draft("two", text="hello?")
    assert harness.cards() == ["Draft for Mira\n\ntwo"]
    assert [sound for sound in harness.telegram.sounds if "Draft for" in sound] == [first]


def test_a_card_goes_when_the_owner_answers_the_person_themselves(harness: Harness) -> None:
    harness.draft("yo")
    harness.owner_writes(MIRA, "hey")
    harness.settle()
    harness.wait(60)
    assert harness.cards() == [] and len(harness.claude.requests) == 1


def test_a_result_for_a_chat_with_a_new_message_is_dropped(harness: Harness) -> None:
    harness.claude.hold()
    harness.draft("old answer")
    harness.writes(MIRA, "wait, something else")
    harness.settle()
    harness.claude.will("new answer")
    harness.claude.release()
    harness.settle()
    assert harness.cards() == [] and harness.events("result_dropped")
    harness.wait(5)
    assert harness.cards() == ["Draft for Mira\n\nnew answer"]


def test_a_result_for_a_chat_that_is_gone_brings_nothing_back(harness: Harness) -> None:
    body = harness.writes(MIRA, "seven?")
    harness.settle()
    harness.claude.hold()
    harness.wait(5)
    harness.deletes(body)
    harness.settle()
    harness.claude.release()
    harness.settle()
    assert harness.cards() == [] and list((harness.data / "chats").iterdir()) == []


def test_two_people_with_the_same_name_can_be_told_apart(harness: Harness) -> None:
    harness.draft("yo")
    harness.draft("hey", person=MIRA_TWO)
    assert harness.own_part().startswith(f"Draft for Mira (…{str(MIRA_TWO)[-2:]})")


def test_a_run_that_fails_is_tried_again_and_then_the_owner_hears_it(harness: Harness) -> None:
    harness.claude.will_fail(Why.UNUSABLE, times=3)
    harness.writes(MIRA, "hi")
    harness.settle()
    for _ in range(4):
        harness.wait(60)
    assert len(harness.claude.requests) == 3 and "I tried 3 times" in harness.cards()[0]
    harness.draft("better now", text="hello?")
    assert harness.cards() == ["Draft for Mira\n\nbetter now"]


def test_a_draft_that_telegram_never_takes_does_not_stop_the_others(harness: Harness) -> None:
    harness.telegram.fail["sendMessage"] = TelegramRejectedError(400)
    harness.draft("bad")
    del harness.telegram.fail["sendMessage"]
    harness.draft("good", person=OWEN)
    assert harness.cards("Owen") and harness.events("card_refused")


def test_a_card_with_key_points_of_an_older_raven_stays_and_can_be_answered(harness: Harness) -> None:
    harness.claude.will_ask("- She is sad\n- Ask how she is")
    harness.writes(MIRA, "my dog died")
    harness.settle()
    harness.wait(5)
    [path] = harness.data.glob(f"chats/{MIRA}/state.json")
    state = json.loads(path.read_text())
    state["card"]["shows"] = "key_points"
    path.write_text(json.dumps(state))
    harness.start()
    harness.types("/inbox")
    harness.tap("Mira")
    assert "- She is sad\n- Ask how she is" in harness.cards()[0]
