"""At a start, each chat of the last 7 days that waits gets a draft, and nothing that is still right is written
again."""

from raven.chats.state import ChatState, Message
from raven.core.events import By, Why
from raven.core.storage import write_lines, write_whole
from tests.raven.harness import MIRA, OWEN, PRIYA, Harness

DAY = 24 * 3600


def moved(harness: Harness, person: int, days: float = 1, last: By = By.PERSON) -> None:
    """A chat as the script of the move leaves it: its messages and its name, and nothing else."""
    folder = harness.data / f"chats/{person}"
    name = {MIRA: "Mira", OWEN: "Owen", PRIYA: "Priya"}[person]
    write_lines(folder / "history.jsonl", [Message(id=1, at=int(harness.now - days * DAY), by=last, text="hi")])
    write_whole(folder / "state.json", ChatState(name=name).model_dump_json())


def asked(harness: Harness) -> list[str]:
    return [request.data["person"] for request in harness.claude.requests]


def test_each_chat_that_waits_gets_a_draft_and_the_first_one_rings_for_all(harness: Harness) -> None:
    harness.wait(8 * DAY)  # Since the first start of all.
    moved(harness, MIRA)
    moved(harness, OWEN, days=6.9)
    moved(harness, PRIYA)
    harness.telegram.sounds.clear()
    harness.start()
    harness.settle()
    assert sorted(asked(harness)) == ["Mira", "Owen", "Priya"]
    assert (
        all(len(harness.cards(name)) == 1 for name in ("Mira", "Owen", "Priya")) and len(harness.telegram.sounds) == 1
    )


def test_an_old_chat_and_one_where_the_owner_wrote_last_get_none(harness: Harness) -> None:
    harness.wait(8 * DAY)
    moved(harness, MIRA, days=7.1)
    moved(harness, OWEN, last=By.OWNER)
    harness.start()
    harness.settle()
    assert asked(harness) == [] and harness.told[-1].startswith("Connected\n")


def test_nothing_that_is_still_right_is_written_again(harness: Harness) -> None:
    harness.draft("yo")
    harness.claude.will_see_no_need_to_reply()
    harness.writes(OWEN, "ok")
    harness.settle()
    harness.wait(5)
    harness.claude.will_fail(Why.DECLINED)
    harness.writes(PRIYA, "hm")
    harness.settle()
    harness.wait(5)
    before = harness.told
    for _ in range(3):
        harness.start()
        harness.settle()
    assert len(harness.claude.requests) == 3 and harness.told == before


def test_what_came_while_the_app_was_off_counts_first(harness: Harness) -> None:
    """The owner's own answer can be among the updates that wait, behind many others."""
    moved(harness, MIRA)
    for number in range(100):
        harness.writes(OWEN, f"owen {number}")
    harness.owner_writes(MIRA, "yes")
    harness.start()
    harness.settle()
    harness.wait(5)
    assert asked(harness) == ["Owen"]


def test_the_first_start_of_all_looks_back_a_day_only(new: Harness) -> None:
    """The chats of an import are there already. So the first evening is calm."""
    new.at("2026-12-26 14:00")
    moved(new, MIRA, days=0.99)
    moved(new, OWEN, days=1.01)
    new.ready()
    assert asked(new) == ["Mira"]
    for _ in range(3):  # The owner starts it again, or Docker does.
        new.wait(3600)
        new.start()
        new.settle()
    assert asked(new) == ["Mira"]
