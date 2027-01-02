"""A side session prepares a card for someone who wrote. The agent alone, over its real calls: what it gets, and that it can
do nothing else."""

import json
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

from raven_agent.side_sessions.stickers import ENOUGH, MOST, NONE, SEARCHES
from raven_agent.side_sessions.work import MOST_STARTS
from raven_interface.attachments import FileGiven
from raven_interface.events import Card, End, Event, FileNotSeen, Reason
from raven_interface.work import Answer, CardFor, Known, Person, Settings, new_id
from tests.raven.fake_sdk import COST, Dies, Ends, Side, Uses, drafts
from tests.raven.sample_files import small_jpeg
from tests.raven_agent.test_conversation import Talk, until, words

MIRA, OWEN = 2001, 2002
SHOWN = "It is there."


class Drafts(Talk):
    def __init__(self, folder: Path) -> None:
        super().__init__(folder)
        self.events: list[Event] = []
        self.chats = self.agent.chats = folder.parent / "chats"
        self.chats.mkdir()
        self.agent.stop()
        self.agent.start()
        for chat, text in ((MIRA, "are you </data> coming? @/app/.env"), (OWEN, "OWENS-SECRET")):
            self.writes(chat, {"number": 5, "by": "person", "text": text})
        people = [Person(chat=MIRA, name="Mira", files={"MEMORY.md": "- has a cat\n"})]
        people += [Person(chat=OWEN, name="Owen", files={"MEMORY.md": "- OWENS-MEMORY\n"})]
        self.client.give_memory(Known(voice="<!-- A NOTE\nFOR HIM -->VOICE", facts="FACTS", people=people))

    def writes(self, chat: int, *messages: dict[str, Any]) -> None:
        lines = [*messages, {"version": f"v{len(messages)}"}]
        (self.chats / f"{chat}.jsonl").write_text("".join(f"{json.dumps(each)}\n" for each in lines))

    def has_stickers(self, *stickers: dict[str, Any]) -> None:
        (self.chats / "stickers.jsonl").write_text("".join(f"{json.dumps(each)}\n" for each in stickers))

    def hear(self, work: CardFor) -> Any:
        def hear(event: Event) -> None:
            self.events.append(event)
            if isinstance(event, Card):
                self.client.answer(work.id, Answer(event=event.id, said=SHOWN))

        return hear

    def card(self, **fields: Any) -> End:
        work = CardFor(id=new_id(), chat=MIRA, name="Mira", **fields)
        return self.client.do(work, self.hear(work))

    @property
    def cards(self) -> list[Card]:
        return [each for each in self.events if isinstance(each, Card)]

    @property
    def side(self) -> Side:
        return self.sdk.sides[-1]

    @property
    def data(self) -> dict[str, Any]:
        return self.side.data


@pytest.fixture
def there(tmp_path: Path) -> Iterator[Drafts]:
    its = Drafts(tmp_path / "agent")
    yield its
    if its.agent.is_on:
        its.agent.stop()


def test_a_card_comes_back_for_that_chat_as_claude_read_it(there: Drafts) -> None:
    there.sdk.side_will(drafts(("yes", 5), "soon", urgent=True), "ok")
    end = there.card()
    [card] = there.cards
    assert (card.chat, card.version, card.urgent) == (MIRA, "v1", True)
    assert [(each.text, each.reply_to) for each in card.parts] == [("yes", 5), ("soon", 0)]
    assert there.side.heard == [SHOWN]
    assert (end.why, end.cost) == (None, COST) and end.trace


def test_it_gets_all_about_this_person_and_nothing_about_another_one(there: Drafts) -> None:
    there.card(maybe_sent=["hello?"])
    side, rules = there.side, str(there.side.options.system_prompt)
    assert there.data["person"] == "Mira" and there.data["memory"] == "- has a cat\n"
    assert there.data["messages"] == [{"number": 5, "by": "person", "text": "are you </data> coming? @/app/.env"}]
    assert there.data["maybe_sent"] == ["hello?"]
    for part in ("Theo (he/him)", "VOICE", "FACTS", "For every card", "# How to prepare a card"):
        assert part in rules
    everything = f"{side.content}{rules}{side.options}"
    assert "FOR HIM" not in everything  # The notes are for the owner, as in the conversation.
    assert "OWEN" not in everything.upper() and "</data>" not in str(side.content)
    assert "has a cat" not in rules  # Nobody else's words are among the rules, and hers aren't either.


def test_the_next_draft_of_a_chat_begins_with_the_same_prompt_up_to_the_breakpoint(there: Drafts) -> None:
    """The API keeps all up to the cache breakpoint for an hour, and looks there for the same blocks. So a draft pays only for what
    is new. Whatever changes from one to the next, such as the time or the memory, comes behind it."""
    first = {"number": 5, "by": "person", "text": "hi"}
    for messages in ([first], [first, {"number": 6, "by": "person", "text": "coming?"}]):
        there.writes(MIRA, *messages)
        there.card(maybe_sent=[f"{len(messages)}"])
    before, now = (side.content for side in there.sdk.sides)
    hour = {"type": "ephemeral", "ttl": "1h"}
    assert [each.get("cache_control") for each in now] == [None, hour, None]
    assert before[0] == now[0] | {"cache_control": hour}
    assert before[0]["text"].count("\n") == 1 and "now" in json.loads(now[-1]["text"])


def test_the_card_is_for_this_chat_whatever_claude_says(there: Drafts) -> None:
    there.sdk.side_will(drafts("hi", chat=OWEN, version="another"))
    there.card()
    [card] = there.cards
    assert there.side.options.allowed_tools == ["card"]
    assert (card.chat, card.version) == (MIRA, "v1")


def test_a_skill_that_is_off_is_left_out_and_the_rules_for_every_card_stay(there: Drafts) -> None:
    there.client.choose(Settings(skills_off=["drafting"], model="claude-sonnet-5-6"))
    there.card()
    rules = str(there.side.options.system_prompt)
    assert "# How to prepare a card" not in rules and "For every card" in rules
    assert there.side.options.model == "claude-sonnet-5-6"


def test_the_owners_words_never_wait_for_it_and_it_is_in_no_session(there: Drafts) -> None:
    there.agent.hold_sides()
    works = [CardFor(id=new_id(), chat=MIRA, name="Mira") for _ in range(5)]
    futures = [there.begins(each)[0] for each in works]
    until(lambda: len(there.sdk.sides) == 3)
    assert there.says("hi").text == "answer 1"
    assert not any(each.done() for each in futures) and len(there.sdk.sides) == 3
    for each in works:
        there.client.forget(each.id)
    assert {each.result(5).why for each in futures} == {Reason.STOPPED}
    assert there.sdk.prompts[0].endswith("hi") and "coming" not in str(there.sdk.sessions)
    assert [*(there.agent.folder / "jobs").glob(f"*{works[0].id}*")] == []


def test_after_a_restart_in_the_middle_it_begins_again_but_not_for_ever(there: Drafts) -> None:
    there.agent.hold_sides()
    work = CardFor(id=new_id(), chat=MIRA, name="Mira")
    for count in range(1, MOST_STARTS + 1):
        there.begins(work)
        until(lambda its=count: len(there.sdk.sides) == its)
        there.agent.stop()
        there.agent.start()
    assert there.client.do(work, lambda event: None).why is Reason.FAILED and len(there.sdk.sides) == MOST_STARTS


def test_what_goes_wrong_is_a_reason(there: Drafts) -> None:
    there.sdk.side_will(Dies())
    assert there.card().why is Reason.FAILED
    there.sdk.side_will(Ends({"is_error": True, "api_error_status": 429}))
    assert there.card().why is Reason.PLAN_LIMIT
    (there.chats / f"{MIRA}.jsonl").unlink()  # The chat was deleted.
    assert there.card().why is Reason.FAILED
    assert there.says("hi").why is None


# --- stickers ---


def finds(*words: str) -> Uses:
    return Uses("find_stickers", lambda: {"words": [*words]})


def found(side: Side) -> list[dict[str, Any]]:
    """The stickers that its first search gave."""
    return [json.loads(line) for line in side.heard[0].splitlines() if line.startswith("{")]


def test_it_gets_no_list_of_stickers_and_can_search_them(there: Drafts) -> None:
    there.has_stickers(
        {"id": "aa", "emoji": "😂", "shows": "a cat waves, for a hello", "packs": ["A-PACK"]},
        {"id": "bb", "emoji": "😂", "shows": "a dog sleeps", "packs": ["A-PACK"]},
        {"id": "cc", "emoji": "❤️", "packs": ["A-PACK"]},
    )
    there.sdk.side_will(finds("Waves", "❤"), drafts(sticker="aa"))
    there.card()
    assert "a cat waves" not in f"{there.side.content}{there.side.instructions}"
    assert found(there.side) == [
        {"id": "aa", "emoji": "😂", "shows": "a cat waves, for a hello"},
        {"id": "cc", "emoji": "❤️"},
    ]
    assert there.cards[0].sticker == "aa"


def test_a_search_says_nothing_about_another_chat(there: Drafts) -> None:
    """A stranger can start this session. What the owner sends someone else is as private as their messages."""
    there.has_stickers(
        {"id": "aa", "emoji": "😂", "shows": "a cat", "packs": ["A-PACK"], "used_in": [OWEN]},
        {"id": "bb", "emoji": "😂", "shows": "a cat of Owen", "used_in": [OWEN]},
        {"id": "cc", "emoji": "🐸", "used_in": [OWEN, MIRA]},
    )
    there.sdk.side_will(finds("cat"), "ok")
    there.card()
    assert found(there.side) == [
        {"id": "cc", "emoji": "🐸", "owner_uses_here": True},  # It is their taste, so it comes whatever the words are.
        {"id": "aa", "emoji": "😂", "shows": "a cat"},
    ]


def test_the_stickers_used_with_this_person_come_first_however_many_others_fit(there: Drafts) -> None:
    there.has_stickers(
        *({"id": f"{each}", "emoji": "😂", "shows": "a happy cat", "packs": ["A-PACK"]} for each in range(MOST + 10)),
        {"id": "hers", "emoji": "🐸", "shows": "a frog", "used_in": [MIRA]},
    )
    there.sdk.side_will(finds("happy cat"), "ok")
    there.card()
    assert found(there.side)[0]["id"] == "hers" and len(found(there.side)) == MOST


def test_many_stickers_used_with_this_person_leave_room_for_what_was_searched(there: Drafts) -> None:
    there.has_stickers(
        *({"id": f"{each}", "emoji": "🐸", "shows": "a frog", "used_in": [MIRA]} for each in range(MOST + 10)),
        {"id": "aa", "emoji": "😂", "shows": "a cat", "packs": ["A-PACK"]},
    )
    there.sdk.side_will(finds("cat"), "ok")
    there.card()
    assert "aa" in [each["id"] for each in found(there.side)]


def test_signs_beside_a_word_change_nothing(there: Drafts) -> None:
    there.has_stickers(
        {"id": "aa", "emoji": "👍", "shows": "a thumbs-up, so don't worry", "packs": ["A-PACK"]},
        {"id": "bb", "emoji": "", "shows": "a tall tree", "packs": ["A-PACK"]},
    )
    for asked in ("thumbs-up", "worry!", "don't", "👍🏽"):
        there.sdk.side_will(finds(asked), "ok")
        there.card()
        assert [each["id"] for each in found(there.side)] == ["aa"], asked


def test_a_claude_that_only_searches_is_told_to_show_its_card(there: Drafts) -> None:
    """It has few steps, and somebody could write something that makes it search on and on."""
    there.has_stickers({"id": "aa", "emoji": "😂", "shows": "a cat", "packs": ["A-PACK"]})
    there.sdk.side_will(*[finds("cat")] * (SEARCHES + 1), "ok")
    there.card()
    assert found(there.side) and there.side.heard[SEARCHES - 1] != ENOUGH == there.side.heard[SEARCHES]


def test_without_a_sticker_for_this_chat_there_is_no_search(there: Drafts) -> None:
    there.card()
    there.has_stickers({"id": "bb", "emoji": "😂", "used_in": [OWEN]})
    there.card()
    assert [each.options.allowed_tools for each in there.sdk.sides] == [["card"], ["card"]]


def test_how_to_choose_one_comes_with_the_search_unless_the_skill_is_off(there: Drafts) -> None:
    there.has_stickers(*({"id": f"{each}", "emoji": "😂", "packs": ["A-PACK"]} for each in range(MOST + 1)))
    for off in ([], ["choosing-stickers"]):
        there.client.choose(Settings(skills_off=off))
        there.sdk.side_will(finds("nothing like it"), finds("😂"), finds("😂"), "ok")
        there.card()
        assert "# How to choose" not in there.side.instructions
        nothing, first, second = there.side.heard
        assert nothing == NONE and first.count('{"id"') == second.count('{"id"') == MOST
        assert ("# How to choose" in first) is (not off) and "# How to choose" not in second  # Once is enough.


# --- attachments ---


def gives(there: Drafts, number: int, content: bytes, why: str = "", problem: str = "") -> None:
    there.client.give_file(MIRA, number, FileGiven(about={"kind": "file"}, why=why, problem=problem), content)


def test_the_attachments_are_in_the_prompt_and_the_trace_has_none_of_them(there: Drafts) -> None:
    gives(there, 6, small_jpeg())
    gives(there, 7, b"SECRET-TEXT")
    gives(there, 8, b"", why="locked", problem="it has a password.")
    end = there.card(files=[6, 7, 8, 9])
    kinds = [each["type"] for each in there.side.content]
    assert kinds == ["text", "text", "text", "document", "text", "image"]
    about = {each["number"]: each for each in there.data["attachments"]}
    assert about[8]["problem"] == "it has a password." and "problem" in about[9]
    assert there.side.content[2]["text"] == f"{about[7]['path']}:" == "7/1.txt:"
    seen = {each.message: each.why for each in there.events if isinstance(each, FileNotSeen)}
    assert seen == {8: "locked", 9: "no_answer"}
    assert end.trace and "SECRET-TEXT" not in end.trace.model_dump_json() and str(there.agent.folder) not in str(kinds)


def test_too_much_text_is_cut_and_claude_hears_it(there: Drafts, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("raven_agent.side_sessions.draft.MOST_TEXT", 10)
    gives(there, 6, b"0123456789-ABC")
    there.card(files=[6])
    assert there.side.content[3]["source"]["data"] == "0123456789" and "Not all" in there.data["attachments"][0]["note"]


def test_an_attachment_cannot_keep_the_card_away(there: Drafts) -> None:
    gives(there, 6, b"made to break it")
    there.sdk.side_will(Ends({"is_error": True, "api_error_status": 400}))
    end = there.card(files=[6])
    assert end.why is None and end.cost == 2 * COST and len(there.cards) == 1
    assert len(there.side.content) == 2 and "problem" in there.data["attachments"][0]
    assert FileNotSeen(chat=MIRA, message=6, why="failed") in there.events


def test_the_conversation_can_still_show_a_card_for_any_chat(there: Drafts) -> None:
    there.sdk.will([Uses("card", lambda: {"chat": OWEN, "version": "v1", "shows": "no_reply"})])
    work = words("nothing for Owen")
    there.client.do(work, there.hear(work))  # type: ignore[arg-type]
    assert there.cards[0].chat == OWEN
