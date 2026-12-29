"""What the memory has from a message that was edited or deleted goes, whatever Claude answers and whenever the agent stops."""

import json
from collections.abc import Iterator
from datetime import datetime
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import pytest

from raven_agent.files import memory
from raven_agent.files.disk import write_whole
from raven_agent.files.memory import MemoryFolder
from raven_interface.events import End, FileWanted, Reason
from raven_interface.work import Answer, Correct, Known, Person, Words, new_id
from tests.raven.fake_sdk import Ends, Side, Uses
from tests.raven_agent.test_conversation import Talk, until

MIRA, OWEN = 2001, 2002
CAT = "- Has a cat called HUSH (the person wrote it, 24 Dec 2026, 5012)\n"
TEA = "- Likes tea (the person wrote it, 24 Dec 2026, 5015)\n"
ROWS = "- Rows with Mira's cat HUSH (Mira wrote it, 24 Dec 2026, 5012)\n"
KNOWN = Known(
    voice="VOICE\n",
    facts="FACTS\n",
    people=[
        Person(chat=MIRA, name="Mira", files={"MEMORY.md": CAT + TEA}),
        Person(chat=OWEN, name="Owen", files={"MEMORY.md": TEA}),
    ],
)


class Corrects(Talk):
    def __init__(self, folder: Path) -> None:
        super().__init__(folder)
        self.chats = self.agent.chats = folder.parent / "chats"
        self.chats.mkdir()
        self.restarts()
        self.client.give_memory(KNOWN)
        self.folder = folder / "work/memory"

    def restarts(self) -> None:
        self.agent.stop()
        self.agent.start()

    def correct(self, **fields: Any) -> End:
        return self.client.do(Correct(id=new_id(), chat=MIRA, **fields), lambda event: None)

    def of(self, name: str) -> str:
        return (self.folder / name).read_text()

    @property
    def mira(self) -> str:
        return self.of(f"mira-{MIRA}.md")

    @property
    def sides(self) -> list[Side]:
        return self.sdk.sides


@pytest.fixture
def its(tmp_path: Path) -> Iterator[Corrects]:
    its = Corrects(tmp_path / "agent")
    yield its
    if its.agent.is_on:
        its.agent.stop()


def test_claude_corrects_the_file_that_names_a_deleted_message(its: Corrects) -> None:
    its.sdk.side_will({"text": TEA})
    end = its.correct(deleted=[5012])
    assert its.mira == TEA and end.corrected == [MIRA] and end.why is None
    [side] = its.sides
    assert json.loads(side.text) == {"file": CAT + TEA, "deleted": [5012], "edited": []}
    assert side.options.allowed_tools == [] and end.trace is None  # It would have the old words.


def test_after_an_edit_claude_gets_the_new_words(its: Corrects) -> None:
    lines = [{"number": 5012, "by": "person", "text": "my cat is <Waffle>"}, {"version": "x"}]
    (its.chats / f"{MIRA}.jsonl").write_text("\n".join(map(json.dumps, lines)))
    new = CAT.replace("HUSH", "Waffle") + TEA
    its.sdk.side_will({"text": new})
    its.correct(edited=[5012, 4000])
    assert json.loads(its.sides[0].text)["edited"] == [lines[0], {"number": 4000}] and "<" not in its.sides[0].text
    assert its.mira == new


def test_a_note_of_the_owner_stays_and_claude_does_not_see_it(its: Corrects) -> None:
    note, about_it = "<!-- ask her\nabout June -->", "<!-- HUSH is from 5012 -->"
    (its.folder / f"mira-{MIRA}.md").write_text(f"{note}\n{about_it}\n{CAT}{TEA}")
    its.sdk.side_will({"text": TEA})
    its.correct(deleted=[5012])
    assert "<!--" not in json.loads(its.sides[0].text)["file"] and its.mira == f"{TEA}{note}\n"
    (its.folder / f"mira-{MIRA}.md").write_text(f"{note}\n{about_it}\n{CAT}{TEA}")
    its.correct(deleted=[5012], by_program=True)
    assert its.mira == f"{note}\n\n{TEA}"


def test_an_answer_that_changes_another_entry_does_not_count(its: Corrects) -> None:
    its.sdk.side_will({"text": TEA.replace("tea", "gin")})
    end = its.correct(deleted=[5012])
    assert end.why is Reason.FAILED and its.mira == CAT + TEA


def test_a_message_that_no_file_names_costs_nothing(its: Corrects) -> None:
    end = its.correct(deleted=[2026, 24, MIRA], edited=[1])  # A date and a chat are no message.
    assert end.corrected == [] and end.why is None and its.sides == []


def test_the_files_of_others_and_of_nobody_are_corrected_too(its: Corrects) -> None:
    (its.folder / f"owen-{OWEN}.md").write_text(ROWS + TEA)
    (its.folder / "facts.md").write_text("FACTS\n" + CAT)
    its.sdk.side_will({"text": "FACTS\n"})
    its.sdk.side_will({"text": TEA})
    its.sdk.side_will({"text": TEA})
    end = its.correct(deleted=[5012])
    assert end.corrected and {*end.corrected} == {MIRA, OWEN, None}
    assert its.mira == its.of(f"owen-{OWEN}.md") == TEA and its.of("facts.md") == "FACTS\n"


def test_an_entry_that_claude_left_goes_and_the_rest_of_its_answer_counts(its: Corrects) -> None:
    its.sdk.side_will({"text": f"{CAT}- Likes cats\n{TEA}"})
    assert its.correct(deleted=[5012]).why is None
    assert its.mira == f"- Likes cats\n{TEA}"


@pytest.mark.parametrize(
    ("does", "why"),
    [
        ({"text": " \n"}, Reason.FAILED),  # The tea would be lost too.
        (RuntimeError("PRIVATE"), Reason.FAILED),
        (Ends({"stop_reason": "refusal"}), Reason.DECLINED),
        (Ends({"is_error": True, "api_error_status": 429}), Reason.PLAN_LIMIT),
    ],
)
def test_a_bad_answer_changes_nothing_and_without_claude_each_entry_goes(its: Corrects, does: Any, why: Reason) -> None:
    its.sdk.side_will(does)
    end = its.correct(deleted=[5012])
    assert end.why is why and end.corrected == [MIRA] and its.mira == CAT + TEA
    assert its.correct(deleted=[5012], by_program=True).why is None
    assert its.mira == TEA and len(its.sides) == 1


def test_a_file_that_had_nothing_else_can_be_empty(its: Corrects) -> None:
    for _ in range(2):
        its.sdk.side_will({"text": ""})
    assert its.correct(deleted=[5012, 5015]).why is None and its.mira == ""


def test_what_the_conversation_writes_meanwhile_is_never_overwritten(its: Corrects) -> None:
    its.agent.hold_sides()
    its.sdk.side_will({"text": TEA})
    future, _ = its.begins(Correct(id=new_id(), chat=MIRA, deleted=[5012]))
    until(lambda: its.sides)
    (its.folder / f"mira-{MIRA}.md").write_text(CAT + TEA + "- NEW\n")
    its.sdk.side_will({"text": TEA + "- NEW\n"})
    its.agent.release_sides()
    end = future.result(10)
    assert its.mira == TEA + "- NEW\n" and end.why is None and len(its.sides) == 2


def test_a_deleted_chat_takes_its_file_and_its_line_in_the_index_along(its: Corrects) -> None:
    (its.folder / f"owen-{OWEN}.md").write_text(ROWS + TEA)
    its.sdk.side_will({"text": TEA})
    end = its.correct(deleted=[5012], is_gone=True)
    assert end.corrected == [MIRA, OWEN] and not (its.folder / f"mira-{MIRA}.md").exists()
    assert its.of("MEMORY.md") == f"- [owen-{OWEN}](owen-{OWEN}.md)\n" and its.of(f"owen-{OWEN}.md") == TEA
    assert its.correct(deleted=[5012], is_gone=True).corrected == []


def test_what_the_conversation_saves_again_is_taken_out_at_the_end_of_its_answer(its: Corrects) -> None:
    its.sdk.side_will({"text": TEA})
    its.correct(deleted=[5012])
    its.restarts()

    def saves() -> dict[str, Any]:
        (its.folder / f"owen-{OWEN}.md").write_text(ROWS + TEA)
        return {"chat": 1, "number": 1}

    its.sdk.will([Uses("get_file", saves), "ok"])
    work = Words(id=new_id(), at=0, text="and?")

    def hear(event: Any) -> None:
        if isinstance(event, FileWanted):
            its.client.answer(work.id, Answer(event=event.id))

    end = its.client.do(work, hear)
    assert its.of(f"owen-{OWEN}.md") == TEA and end.corrected == [OWEN]


def test_after_the_next_night_no_copy_has_the_words(its: Corrects) -> None:
    def copies() -> str:
        return "".join(path.read_text() for path in its.agent.folder.glob("memory-of-*/*"))

    def night(day: int) -> datetime:
        return datetime(2026, 12, day, 3, tzinfo=ZoneInfo("Australia/Perth"))

    folder = MemoryFolder(its.agent.folder)
    folder.copy_if_due(night(26))
    its.sdk.side_will({"text": TEA})
    its.correct(deleted=[5012])
    assert "HUSH" in copies()
    folder.copy_if_due(night(27))
    assert "HUSH" not in copies() and "tea" in copies()


@pytest.mark.parametrize("is_gone", [False, True])
@pytest.mark.parametrize("after", [False, True])
def test_a_stop_at_any_write_leaves_no_word_after_the_next_try(
    its: Corrects, monkeypatch: pytest.MonkeyPatch, is_gone: bool, after: bool
) -> None:
    """And if the stop hid whose files were corrected, the end says that nobody knows."""
    for step in range(1, 20):
        (its.agent.folder / "deleted.json").unlink(missing_ok=True)
        for name, text in ((f"mira-{MIRA}.md", CAT + TEA), (f"owen-{OWEN}.md", ROWS + TEA)):
            (its.folder / name).write_text(text)
        (its.folder / "MEMORY.md").write_text(f"- [mira-{MIRA}](mira-{MIRA}.md)\n- [owen-{OWEN}](owen-{OWEN}.md)\n")
        work, left = Correct(id=new_id(), chat=MIRA, deleted=[5012], is_gone=is_gone), [step]

        def or_stop(path: Path, text: str, left: list[int] = left) -> None:
            left[0] -= 1
            if left[0] == 0:
                if after:
                    write_whole(path, text)
                else:
                    path.with_name(f".{path.name}.new").write_text(text)
                raise OSError
            write_whole(path, text)

        its.sdk.side_results = [[{"text": TEA}] for _ in range(4)]
        with monkeypatch.context() as patch:
            patch.setattr(memory, "write_whole", or_stop)
            future, _ = its.begins(work)
            until(lambda left=left, future=future: left[0] <= 0 or future.done())
            its.agent.stop()
        its.agent.start()
        if left[0] > 0:
            assert step > 2 and future.result().corrected == [MIRA, OWEN]
            return
        its.sdk.side_results = [[{"text": TEA}] for _ in range(4)]
        end = its.client.do(work, lambda event: None)
        assert "HUSH" not in "".join(path.read_text() for path in its.folder.iterdir())
        assert end.corrected and None in end.corrected
    pytest.fail("it always stopped")
