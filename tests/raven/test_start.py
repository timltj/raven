"""At a start, each chat of the last 7 days that waits gets a draft, and nothing that is still right is written
again."""

from raven.chats.state import ChatState, Message
from raven.core.events import By, Why
from raven.core.files import write_lines, write_whole
from tests.raven.cards import asks, card
from tests.raven.world import MIRA, OWEN, PRIYA, World

DAY = 24 * 3600


def moved(world: World, person: int, days: float = 1, last: By = By.PERSON) -> None:
    """A chat as the script of the move leaves it: its messages and its name, and nothing else."""
    folder = world.data / f"chats/{person}"
    name = {MIRA: "Mira", OWEN: "Owen", PRIYA: "Priya"}[person]
    write_lines(folder / "history.jsonl", [Message(id=1, at=int(world.now - days * DAY), by=last, text="hi")])
    write_whole(folder / "state.json", ChatState(name=name).model_dump_json())


def asked(world: World) -> list[str]:
    return [request.data["person"] for request in world.claude.requests]


def test_each_chat_that_waits_gets_a_draft_and_the_first_one_rings_for_all(world: World) -> None:
    world.wait(8 * DAY)  # Since the first start of all.
    moved(world, MIRA)
    moved(world, OWEN, days=6.9)
    moved(world, PRIYA)
    world.telegram.sounds.clear()
    world.start()
    world.settle()
    assert sorted(asked(world)) == ["Mira", "Owen", "Priya"]
    assert all(len(world.cards(name)) == 1 for name in ("Mira", "Owen", "Priya")) and len(world.telegram.sounds) == 1


def test_an_old_chat_and_one_where_the_owner_wrote_last_get_none(world: World) -> None:
    world.wait(8 * DAY)
    moved(world, MIRA, days=7.1)
    moved(world, OWEN, last=By.OWNER)
    world.start()
    world.settle()
    assert asked(world) == [] and world.told[-1].startswith("Connected\n")


def test_nothing_that_is_still_right_is_written_again(world: World) -> None:
    world.draft("yo")
    world.claude.will_see_no_need_to_reply()
    world.writes(OWEN, "ok")
    world.settle()
    world.wait(5)
    world.claude.will_fail(Why.DECLINED)
    world.writes(PRIYA, "hm")
    world.settle()
    world.wait(5)
    before = world.told
    for _ in range(3):
        world.start()
        world.settle()
    assert len(world.claude.requests) == 3 and world.told == before


def test_what_came_while_the_app_was_off_counts_first(world: World) -> None:
    """The owner's own answer can be among the updates that wait, behind many others."""
    moved(world, MIRA)
    for number in range(100):
        world.writes(OWEN, f"owen {number}")
    world.owner_writes(MIRA, "yes")
    world.start()
    world.settle()
    world.wait(5)
    assert asked(world) == ["Owen"]


def test_a_message_after_the_start_rings_again(world: World) -> None:
    moved(world, MIRA)
    moved(world, OWEN)
    world.claude.hold()
    world.start()
    world.settle()
    world.telegram.sounds.clear()
    world.writes(OWEN, "hello?")
    world.settle()
    world.claude.release()
    world.settle()
    world.wait(5)
    assert [text.split("\n")[0] for text in world.telegram.sounds] == ["New from Mira", "New from Owen"]


def test_the_first_start_of_all_looks_back_a_day_only(new: World) -> None:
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


def test_a_chat_that_was_too_old_at_the_first_start_waits_for_the_person_or_for_the_owner(new: World) -> None:
    for person in (MIRA, OWEN, PRIYA):
        moved(new, person, days=2)
    new.ready()
    edited = new.message(PRIYA, PRIYA, text="hi!", edit_date=int(new.now))
    new.push("edited_business_message", {**edited, "message_id": 1, "date": int(new.now - 2 * DAY)})
    new.settle()
    new.wait(60)
    new.start()
    new.settle()
    assert asked(new) == [] and new.cards() == []
    new.writes(MIRA, "yo")
    new.settle()
    new.wait(5)
    asks(new, card(new, OWEN, "I'll come"), text="write owen that I come")
    assert asked(new) == ["Mira"] and new.cards("Owen")[0].startswith("Draft for Owen\n\nI'll come")


def test_after_the_first_start_seven_days_count(new: World) -> None:
    """Also for a message that came right after it."""
    moved(new, MIRA, days=2)
    new.ready()
    new.wait(5 * DAY)
    moved(new, OWEN, days=4.9)
    new.start()
    new.settle()
    assert asked(new) == ["Owen"]


def test_a_stop_before_the_first_look_doesnt_make_the_next_start_a_later_one(new: World) -> None:
    moved(new, OWEN, days=2)
    new.pair()
    new.bot.parts.app.change(first_start_at=0)  # As if it had stopped after the updates were stored.
    new.start()
    new.settle()
    assert asked(new) == []
