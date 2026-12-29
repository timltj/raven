"""What the agent can read of the chats. That it can't change it, `test_agent_in_docker.py` proves."""

import json
from typing import Any

from tests.raven.world import MIRA, MIRA_TWO, OWEN, World


def files(world: World) -> dict[str, str]:
    return {path.name: path.read_text() for path in (world.data / "history").iterdir()}


def index(world: World) -> list[dict[str, Any]]:
    found: list[dict[str, Any]] = json.loads(files(world)["index.json"])
    return found


def test_it_has_each_chat_and_an_index_with_the_names(world: World) -> None:
    first = world.writes(
        MIRA,
        "hi",
    )
    world.owner_writes(OWEN, "hey")
    world.settle()
    assert {each["chat"]: each["first_name"] for each in index(world)} == {MIRA: "Mira", OWEN: "Owen"}
    line, version = map(json.loads, files(world)[f"{MIRA}.jsonl"].splitlines())
    assert line == {"number": first["message_id"], "by": "person", "at": "Sat 26 Dec 2026, 14:00", "text": "hi"}
    assert version == {"version": world.bot.parts.conversation._chats.version(MIRA)}


def test_two_people_with_one_name_have_a_mark(world: World) -> None:
    for person in (MIRA, MIRA_TWO):
        world.writes(person, "hi")
    world.settle()
    assert len({each["first_name"] for each in index(world)}) == 2


def test_no_username_no_surname_no_whole_link_and_no_number_of_a_file_gets_there(world: World) -> None:
    world.sends_file(MIRA, b"MADE-UP", name="plan.pdf")
    body = world.message(MIRA, MIRA, text="mail mira@example.com or https://example.com/?m=mira@example.com")
    body["chat"]["username"] = body["from"]["username"] = "mira_username"
    world.push("business_message", body)
    world.writes(MIRA_TWO, "hi")  # With two of one name, the owner sees the usernames too.
    world.settle()
    assert "mira_username" in world.stored()
    there = str(files(world))
    assert "plan.pdf" in there
    for private in ("mira_username", "Testsurname", "mira@example.com", "file-1"):
        assert private.lower() not in there.lower()


def test_what_is_edited_or_deleted_in_a_chat_is_gone_at_once(world: World) -> None:
    world.writes(MIRA, "kept")
    edited, deleted = world.writes(MIRA, "EDITED"), world.writes(MIRA, "DELETED")
    other = world.writes(OWEN, "GONE")
    world.settle()
    world.edits(edited, "new words")
    world.deletes(deleted)
    world.deletes(other)
    world.settle()
    there = files(world)
    assert there.keys() == {"index.json", f"{MIRA}.jsonl"} and "new words" in there[f"{MIRA}.jsonl"]
    assert not {"EDITED", "DELETED", "GONE", "Owen"} & set(str(there).replace('"', " ").split())


def test_a_start_writes_all_of_it_again(world: World) -> None:
    """Such as after a restore of a backup, which can bring an older copy."""
    world.writes(MIRA, "hi")
    world.settle()
    before = files(world)
    folder = world.data / "history"
    (folder / f"{MIRA}.jsonl").write_text("OLD")
    (folder / f"{OWEN}.jsonl").write_text("OLD")
    world.start()
    world.settle()
    assert files(world) == before


def test_a_start_takes_away_what_a_stop_left_in_the_middle_of_a_write(world: World) -> None:
    (world.data / f"history/.{OWEN}.jsonl.new").write_text("HALF")
    world.start()
    world.settle()
    assert "HALF" not in str(files(world))
