"""What the agent can read of the chats. That it can't change it, `test_agent_in_docker.py` proves."""

import json
from typing import Any

from tests.raven.harness import MIRA, MIRA_TWO, OWEN, Harness


def files(harness: Harness) -> dict[str, str]:
    return {path.name: path.read_text() for path in (harness.data / "history").iterdir()}


def index(harness: Harness) -> list[dict[str, Any]]:
    found: list[dict[str, Any]] = json.loads(files(harness)["index.json"])
    return found


def test_it_has_each_chat_and_an_index_with_the_names(harness: Harness) -> None:
    first = harness.writes(
        MIRA,
        "hi",
    )
    harness.owner_writes(OWEN, "hey")
    harness.settle()
    assert {each["chat"]: each["first_name"] for each in index(harness)} == {MIRA: "Mira", OWEN: "Owen"}
    line, version = map(json.loads, files(harness)[f"{MIRA}.jsonl"].splitlines())
    assert line == {"number": first["message_id"], "by": "person", "at": "Sat 26 Dec 2026, 14:00", "text": "hi"}
    assert version == {"version": harness.bot.parts.conversation._chats.version(MIRA)}


def test_no_username_no_surname_no_whole_link_and_no_number_of_a_file_gets_there(harness: Harness) -> None:
    harness.sends_file(MIRA, b"MADE-UP", name="plan.pdf")
    body = harness.message(MIRA, MIRA, text="mail mira@example.com or https://example.com/?m=mira@example.com")
    body["chat"]["username"] = body["from"]["username"] = "mira_username"
    harness.push("business_message", body)
    harness.writes(MIRA_TWO, "hi")  # With two of one name, the owner sees the usernames too.
    harness.settle()
    assert "mira_username" in harness.stored()
    there = str(files(harness))
    assert "plan.pdf" in there
    for private in ("mira_username", "Testsurname", "mira@example.com", "file-1"):
        assert private.lower() not in there.lower()


def test_what_is_edited_or_deleted_in_a_chat_is_gone_at_once(harness: Harness) -> None:
    harness.writes(MIRA, "kept")
    edited, deleted = harness.writes(MIRA, "EDITED"), harness.writes(MIRA, "DELETED")
    other = harness.writes(OWEN, "GONE")
    harness.settle()
    harness.edits(edited, "new words")
    harness.deletes(deleted)
    harness.deletes(other)
    harness.settle()
    there = files(harness)
    assert there.keys() == {"index.json", f"{MIRA}.jsonl"} and "new words" in there[f"{MIRA}.jsonl"]
    assert not {"EDITED", "DELETED", "GONE", "Owen"} & set(str(there).replace('"', " ").split())


def test_a_start_writes_all_of_it_again(harness: Harness) -> None:
    """Such as after a restore of a backup, which can bring an older copy."""
    harness.writes(MIRA, "hi")
    harness.settle()
    before = files(harness)
    folder = harness.data / "history"
    (folder / f"{MIRA}.jsonl").write_text("OLD")
    (folder / f"{OWEN}.jsonl").write_text("OLD")
    harness.start()
    harness.settle()
    assert files(harness) == before
