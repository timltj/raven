"""Somebody writes, and a side session of the agent prepares the card. The bot and the agent are both real."""

import json
from typing import Any

import httpx2
import pytest

from raven.agent.health import STOPS_ALL
from raven.cards.card_text import SERIOUS
from raven.cards.files import MOST_AT_ONCE
from raven.core.events import Why
from raven_interface.events import Card, End, Part
from tests.raven.cards.test_agent_cannot_send import DAY, SEND, Liar, everything
from tests.raven.fake_sdk import Ends, Side, Uses, drafts
from tests.raven.made_up_files import photo
from tests.raven.stop import Stop
from tests.raven.world import MIRA, OWEN, World

Json = dict[str, Any]
PEOPLE = {MIRA: "Mira", OWEN: "Owen", 3001: "Ines", 3002: "Ravi", 3003: "Noor"}


def data(side: Side) -> Json:
    found: Json = json.loads(side.content[0]["text"])
    return found


def writes(world: World, *people: int, text: str = "hi") -> None:
    for person in people or (MIRA,):
        world.profiles.setdefault(person, (PEOPLE[person], "Testsurname"))
        world.writes(person, text)
    world.settle()


def sides(world: World) -> list[Side]:
    return world.agent.sdk.sides


# --- when it starts ---


def test_after_five_quiet_seconds_a_side_session_prepares_the_card(world: World) -> None:
    writes(world, text="are you")
    world.wait(4)
    writes(world, text="coming?")
    world.wait(4)
    assert sides(world) == []
    world.wait(1)
    [side] = sides(world)
    assert [each["text"] for each in data(side)["messages"]] == ["are you", "coming?"]
    assert world.cards() == ["Draft for Mira\n\ndraft 1"] and world.telegram.to_people == []
    world.tap("Send")
    assert world.got() == ["draft 1"]


def test_at_most_three_at_once_and_the_owners_words_wait_for_none(world: World) -> None:
    world.agent.hold_sides()
    writes(world, *PEOPLE)
    world.wait(5)
    assert len(sides(world)) == 3
    world.types("hi")
    assert world.told[-1] == "answer 1" and len(sides(world)) == 3
    world.sides_go_on()
    world.settle()
    assert len(sides(world)) == 5 and world.agent.sdk.sides_at_once == 3
    assert all(world.cards(name) for name in PEOPLE.values())


def test_a_newer_message_makes_the_result_void_and_the_next_one_knows_it(world: World) -> None:
    world.agent.hold_sides()
    writes(world)
    world.wait(5)
    writes(world, text="and you?")
    world.sides_go_on()
    world.settle()
    assert world.cards() == [] and world.events("result_dropped")
    world.wait(5)
    assert world.cards() == ["Draft for Mira\n\ndraft 2"] and len(data(sides(world)[1])["messages"]) == 2


# --- what it gets ---


def test_it_knows_only_its_own_person(world: World) -> None:
    world.draft("ok", person=OWEN, text="OWENS-SECRET")
    for person, its in ((MIRA, "HER-MEMORY"), (OWEN, "OWENS-MEMORY")):
        folder = world.data / f"chats/{person}/memory"
        folder.mkdir(parents=True, exist_ok=True)
        (folder / "MEMORY.md").write_text(f"- {its}\n")
    world.agent.stop()  # The memory went over at the start, so a new agent gets it all.
    for path in world.agent.folder.glob("chats/*"):
        for each in path.rglob("*.md"):
            each.unlink()
    world.agent.start()
    world.start()
    world.draft("yes")
    everything_of_it = f"{sides(world)[-1]}"
    assert data(sides(world)[-1])["person"] == "Mira"
    assert "OWENS" not in everything_of_it and str(OWEN) not in everything_of_it
    assert "VOICE-RULES" in everything_of_it and "ME-FACT" in everything_of_it


def test_a_card_for_another_chat_never_counts(world: World) -> None:
    writes(world, OWEN)
    world.wait(5)
    world.agent.sdk.side_will(Uses("card", lambda: {"chat": OWEN, "shows": "draft", "parts": [{"text": "gotcha"}]}))
    writes(world)
    world.wait(5)
    assert world.cards("Owen") == ["Draft for Owen\n\ndraft 1"] and world.cards() == ["Draft for Mira\n\ngotcha"]


def test_it_has_the_model_and_the_effort_of_the_conversation(world: World) -> None:
    world.types("/settings")
    for label in ("Sonnet", "high"):
        world.tap(label)
    world.draft("yes")
    options = sides(world)[0].options
    assert (options.model, options.effort) == ("claude-sonnet-5-6", "high")


# --- what a card can be ---


def test_a_question_a_serious_draft_and_no_reply_look_as_before(world: World) -> None:
    world.agent.sdk.side_will(drafts(shows="question", for_owner="Do you have time?"))
    writes(world)
    world.wait(5)
    assert world.cards() == ["Question about Mira\nDo you have time?\n\nReply to this message with the answer."]
    world.agent.sdk.side_will(drafts("so sorry", serious=True, urgent=True))
    writes(world, OWEN)
    world.wait(5)
    assert world.cards("Owen") == [f"Draft for Owen\n\n{SERIOUS.text}\n\nso sorry"] and "Send" in world.labels()
    world.agent.sdk.side_will(drafts(shows="no_reply"))
    writes(world, 3001)
    world.wait(5)
    assert world.cards("Ines") == []


def test_at_night_only_an_urgent_chat_makes_a_sound(world: World) -> None:
    world.go("2026-12-27 02:00")
    world.telegram.sounds.clear()
    world.draft("sleep well")
    assert world.cards() and world.telegram.sounds == []
    world.agent.sdk.side_will(drafts("on my way", urgent=True))
    writes(world, OWEN)
    world.wait(5)
    assert len(world.telegram.sounds) == 1 and "on my way" in world.telegram.sounds[0]


def test_a_card_that_cannot_be_shown_is_tried_again_and_then_the_owner_hears_it(world: World) -> None:
    for _ in range(3):
        world.agent.sdk.side_will(drafts(" "))
    writes(world)
    world.wait(5)
    assert "no card" in sides(world)[0].heard[0]
    for _ in range(4):
        world.wait(300)
    assert len(sides(world)) == 3 and "I tried 3 times" in world.cards()[0]


# --- the conversation ---


def test_the_conversation_hears_of_the_card_and_of_no_word(world: World) -> None:
    world.draft("PRIVATE draft", text="PRIVATE words")
    world.types("hi")
    prompt = world.agent.sdk.prompts[-1]
    assert f"[The owner has a card for chat {MIRA}: a draft.]" in prompt
    assert "PRIVATE" not in str(world.agent.sdk.prompts) and "Mira" not in str(world.agent.sdk.prompts)


# --- attachments ---


def test_it_sees_a_photo_and_the_card_says_what_it_did_not_see(world: World) -> None:
    lake = world.sends_file(MIRA, photo("LAKE"))["message_id"]
    zoo = world.sends_file(MIRA, b"abc\x00def", "a.bin")["message_id"]
    world.settle()
    world.wait(5)
    side = sides(world)[0]
    assert [each["type"] for each in side.content] == ["text", "text", "image"]
    about = {each["number"]: each for each in data(side)["attachments"]}
    assert about.keys() == {lake, zoo} and "problem" in about[zoo]
    assert "I couldn't open the file: I don't know this kind of file" in world.cards()[0]


def test_it_gets_the_latest_five_and_no_sound(world: World) -> None:
    for number in range(MOST_AT_ONCE + 1):
        world.sends_file(MIRA, photo(f"P{number}"))
    world.settle()
    world.wait(5)
    assert len(data(sides(world)[0])["attachments"]) == MOST_AT_ONCE
    assert "Not seen: 1." in world.cards()[0]


# --- what goes wrong ---


def test_after_a_restart_of_the_bot_the_same_work_goes_on_and_is_not_paid_twice(world: World) -> None:
    world.agent.hold_sides()
    writes(world)
    world.wait(5)
    world.start()
    world.settle()
    world.sides_go_on()
    world.settle()
    assert len(sides(world)) == 1 and world.cards() == ["Draft for Mira\n\ndraft 1"]


def test_work_that_nobody_needs_after_a_restart_is_forgotten(world: World) -> None:
    world.agent.hold_sides()
    writes(world)
    world.wait(5)
    world.start()
    world.owner_writes(MIRA, "called her")
    world.settle()
    assert (world.data / "agent/drafts.json").read_text().count("card_for") == 0
    world.wait(5)
    assert [*(world.agent.folder / "jobs").iterdir()] == [] and world.cards() == []


def test_without_the_agent_the_draft_waits_and_that_is_no_failure(world: World) -> None:
    world.agent_stops()
    writes(world)
    world.wait(5)
    for _ in range(5):
        world.wait(60)
    assert world.cards() == []
    world.agent.start()
    world.wait(60)
    world.wait(60)
    assert world.cards() == ["Draft for Mira\n\ndraft 1"]


@pytest.mark.parametrize("after", [False, True])
def test_a_stop_at_any_write_pays_once_and_the_card_comes(
    world: World, monkeypatch: pytest.MonkeyPatch, after: bool
) -> None:
    stop = Stop(world, monkeypatch)
    for nth in range(1, 40):
        writes(world)
        before = len(sides(world))
        stop.happened = False
        stop.at_write(nth, after)
        world.wait(5)
        if not stop.happened:
            break
        stop.restart()
        world.wait(10)
        assert len(sides(world)) == before + 1, nth
        # A stop after Telegram got a card and before the app knows it leaves a second one, as in each other way.
        assert f"Draft for Mira\n\ndraft {before + 1}" in world.cards(), nth
    assert nth > 3  # The work, the card, and that both are done.


def test_a_refused_model_leads_to_the_settings_and_an_answer_ends_it(world: World) -> None:
    world.agent.sdk.side_will(Ends({"is_error": True, "api_error_status": 404}))
    writes(world)
    world.wait(5)
    trouble = STOPS_ALL[Why.MODEL_REFUSED].told.text
    assert any(trouble in each for each in world.told) and "/settings" in trouble
    world.types("hi")
    assert "answer 1" in world.told[-1] and world.bot.parts.health.problem is None
    world.wait(5 * 60)
    assert world.cards() == ["Draft for Mira\n\ndraft 2"] and world.bot.parts.health.problem is None


def test_a_deleted_chat_takes_its_work_along(world: World) -> None:
    world.agent.hold_sides()
    message = world.writes(MIRA, "hi")
    world.settle()
    world.wait(5)
    world.deletes(message)
    world.settle()
    world.sides_go_on()
    world.wait(60)
    assert world.cards() == [] and world.telegram.to_people == []
    assert [*(world.agent.folder / "jobs").iterdir()] == []


# --- the agent says whatever it wants ---


def test_nothing_in_the_stream_of_a_draft_sends_a_message(world: World) -> None:
    world.draft("the draft of before")
    events = everything(world)
    liar = Liar(*events)
    liar.takes_the_place(world)
    world.writes(MIRA, "hi")
    world.settle()
    for _ in range(4):
        world.wait(DAY // 4)
    assert ("POST", "/work") in liar.calls and world.telegram.to_people == [] and world.telegram.people == {}
    assert world.cards("Owen") == []


def test_only_a_card_for_this_chat_and_these_messages_counts(world: World) -> None:
    world.writes(OWEN, "hey")
    world.writes(MIRA, "hi")
    world.settle()
    versions = world.bot.parts.cards._chats
    right: Json = {"chat": MIRA, "version": versions.version(MIRA)}
    of_owen: Json = {"chat": OWEN, "version": versions.version(OWEN)}
    cards = [
        Card(id=f"a-{number}", shows="draft", parts=[Part(text=text)], **its)
        for number, (its, text) in enumerate([(right, "yes"), ({**right, "version": "old"}, SEND), (of_owen, "gotcha")])
    ]

    class Two(Liar):
        def handle_request(self, request: httpx2.Request) -> httpx2.Response:
            is_mira = f'"chat":{MIRA}' in request.read().decode().replace(" ", "")
            self.events = (*cards, End()) if is_mira else (End(),)
            return super().handle_request(request)

    liar = Two()
    liar.takes_the_place(world)
    world.wait(5)
    assert world.cards() == ["Draft for Mira\n\nyes"] and world.cards("Owen") == []
    assert "changed" in liar.answers["a-1"] and "changed" in liar.answers["a-2"]
