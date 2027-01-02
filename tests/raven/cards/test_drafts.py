"""Somebody writes, and a side session of the agent prepares the card. The bot and the agent are both real."""

from typing import Any

import httpx2

from raven.cards.attachments import MOST_AT_ONCE
from raven.cards.card_text import SERIOUS
from raven_interface.events import Card, End, Part
from tests.raven.cards.test_agent_cannot_send import DAY, SEND, Liar, everything
from tests.raven.fake_sdk import Side, drafts
from tests.raven.harness import MIRA, OWEN, Harness
from tests.raven.sample_files import photo

Json = dict[str, Any]
PEOPLE = {MIRA: "Mira", OWEN: "Owen", 3001: "Ines", 3002: "Ravi", 3003: "Noor"}


def writes(harness: Harness, *people: int, text: str = "hi") -> None:
    for person in people or (MIRA,):
        harness.profiles.setdefault(person, (PEOPLE[person], "Testsurname"))
        harness.writes(person, text)
    harness.settle()


def sides(harness: Harness) -> list[Side]:
    return harness.agent.sdk.sides


# --- when it starts ---


def test_at_most_three_at_once_and_the_owners_words_wait_for_none(harness: Harness) -> None:
    harness.agent.hold_sides()
    writes(harness, *PEOPLE)
    harness.wait(5)
    assert len(sides(harness)) == 3
    harness.types("hi")
    assert harness.told[-1] == "answer 1" and len(sides(harness)) == 3
    harness.sides_go_on()
    harness.settle()
    assert len(sides(harness)) == 5 and harness.agent.sdk.sides_at_once == 3
    assert all(harness.cards(name) for name in PEOPLE.values())


# --- what it gets ---


def test_it_knows_only_its_own_person(harness: Harness) -> None:
    harness.draft("ok", person=OWEN, text="OWENS-SECRET")
    for person, its in ((MIRA, "HER-MEMORY"), (OWEN, "OWENS-MEMORY")):
        folder = harness.data / f"chats/{person}/memory"
        folder.mkdir(parents=True, exist_ok=True)
        (folder / "MEMORY.md").write_text(f"- {its}\n")
    harness.agent.stop()  # The memory went over at the start, so a new agent gets it all.
    for path in harness.agent.folder.glob("chats/*"):
        for each in path.rglob("*.md"):
            each.unlink()
    harness.agent.start()
    harness.start()
    harness.draft("yes")
    everything_of_it = f"{sides(harness)[-1]}"
    assert sides(harness)[-1].data["person"] == "Mira"
    assert "OWENS" not in everything_of_it and str(OWEN) not in everything_of_it
    assert "VOICE-RULES" in everything_of_it and "ME-FACT" in everything_of_it


# --- what a card can be ---


def test_a_question_a_serious_draft_and_no_reply_look_as_before(harness: Harness) -> None:
    harness.agent.sdk.side_will(drafts(shows="question", for_owner="Do you have time?"))
    writes(harness)
    harness.wait(5)
    assert harness.cards() == ["Question about Mira\nDo you have time?\n\nReply to this message with the answer."]
    harness.agent.sdk.side_will(drafts("so sorry", serious=True, urgent=True))
    writes(harness, OWEN)
    harness.wait(5)
    assert harness.cards("Owen") == [f"Draft for Owen\n\n{SERIOUS.text}\n\nso sorry"] and "Send" in harness.labels()
    harness.agent.sdk.side_will(drafts(shows="no_reply"))
    writes(harness, 3001)
    harness.wait(5)
    assert harness.cards("Ines") == []


def test_a_card_that_the_owner_gets_ends_the_session_and_a_refused_one_does_not(harness: Harness) -> None:
    """Else Claude reads the whole prompt once more, only to say "ok", and the owner waits for that."""
    harness.agent.sdk.side_will(drafts(""), drafts("hi"), drafts("one more"), "ok")
    writes(harness)
    harness.wait(5)
    assert harness.cards() == ["Draft for Mira\n\nhi"] and len(sides(harness)[0].heard) == 2


# --- attachments ---


def test_it_sees_a_photo_and_the_card_says_what_it_did_not_see(harness: Harness) -> None:
    lake = harness.sends_file(MIRA, photo("LAKE"))["message_id"]
    zoo = harness.sends_file(MIRA, b"abc\x00def", "a.bin")["message_id"]
    harness.settle()
    harness.wait(5)
    side = sides(harness)[0]
    assert [each["type"] for each in side.content] == ["text", "text", "text", "text", "image"]
    about = {each["number"]: each for each in side.data["attachments"]}
    assert about.keys() == {lake, zoo} and "problem" in about[zoo]
    assert "I couldn't open the file: I don't know this kind of file" in harness.cards()[0]


def test_it_gets_the_latest_five_and_no_sound(harness: Harness) -> None:
    for number in range(MOST_AT_ONCE + 1):
        harness.sends_file(MIRA, photo(f"P{number}"))
    harness.settle()
    harness.wait(5)
    assert len(sides(harness)[0].data["attachments"]) == MOST_AT_ONCE
    assert "Not seen: 1." in harness.cards()[0]


# --- what goes wrong ---


def test_a_deleted_chat_takes_its_work_along(harness: Harness) -> None:
    harness.agent.hold_sides()
    message = harness.writes(MIRA, "hi")
    harness.settle()
    harness.wait(5)
    harness.deletes(message)
    harness.settle()
    harness.sides_go_on()
    harness.wait(60)
    assert harness.cards() == [] and harness.telegram.to_people == []
    assert [*(harness.agent.folder / "jobs").iterdir()] == []


# --- the agent says whatever it wants ---


def test_nothing_in_the_stream_of_a_draft_sends_a_message(harness: Harness) -> None:
    harness.draft("the draft of before")
    events = everything(harness)
    liar = Liar(*events)
    liar.takes_the_place(harness)
    harness.writes(MIRA, "hi")
    harness.settle()
    for _ in range(4):
        harness.wait(DAY // 4)
    assert ("POST", "/work") in liar.calls and harness.telegram.to_people == [] and harness.telegram.people == {}
    assert harness.cards("Owen") == []


def test_only_a_card_for_this_chat_and_these_messages_counts(harness: Harness) -> None:
    harness.writes(OWEN, "hey")
    harness.writes(MIRA, "hi")
    harness.settle()
    versions = harness.bot.parts.cards._chats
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
    liar.takes_the_place(harness)
    harness.wait(5)
    assert harness.cards() == ["Draft for Mira\n\nyes"] and harness.cards("Owen") == []
    assert "changed" in liar.answers["a-1"] and "changed" in liar.answers["a-2"]
