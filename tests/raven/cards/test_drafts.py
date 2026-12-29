"""Somebody writes, and a side session of the agent prepares the card. The bot and the agent are both real."""

import json
from typing import Any

import httpx2

from raven.cards.card_text import SERIOUS
from raven.cards.files import MOST_AT_ONCE
from raven_interface.events import Card, End, Part
from tests.raven.cards.test_agent_cannot_send import DAY, SEND, Liar, everything
from tests.raven.fake_sdk import Side, drafts
from tests.raven.made_up_files import photo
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
