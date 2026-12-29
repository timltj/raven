"""The attachments of an export: what comes in, what stays out, and that the bot can open them. Anyone can have sent
them, so their names and sizes are data of a stranger."""

from pathlib import Path
from typing import Any

import pytest

from raven_import import decryption
from tests.raven.agent.test_attachments import seen
from tests.raven.harness import MIRA, OWEN, Harness
from tests.raven.sample_files import JPG, MP4, PDF, PNG, small_jpeg
from tests.raven_import.fake_export import INDEX_ID, Move

Json = dict[str, Any]
LATER = "2026-12-21 11:00"
LARGEST = 20 * 1024 * 1024
SMALL = small_jpeg(9, 9)


def on_disk(move: Move, person: int = OWEN) -> dict[str, bytes]:
    folder = move.data / f"chats/{person}/attachments"
    return {path.name: path.read_bytes() for path in folder.iterdir()} if folder.exists() else {}


def asks_about(harness: Harness, number: int, person: int = OWEN) -> Json:
    """The owner asks about a message, and this is what Claude gets."""
    return seen(harness, person, number)


def changes(harness: Harness, person: int, number: int, **content: Any) -> Json:
    """A message of the export, as Telegram has it now."""
    return {**harness.message(person, person, **content), "message_id": number}


# --- the way of each kind ---


def test_a_draft_sees_a_photo_of_the_export(move: Move) -> None:
    move.export.sends(MIRA, MIRA, 111, "2026-12-26 09:00", "photo", PNG, text="look at this!!")
    move.fill()
    harness = move.start()
    [file] = harness.claude.requests[0].data["attachments"]
    assert (file["number"], file["kind"]) == (111, "image")
    assert (harness.agent.folder / f"files/{MIRA}/111/1.png").read_bytes() == PNG
    assert harness.telegram.downloads == []
    assert harness.claude.requests[0].data["messages"][-1]["text"] == "[photo] look at this!!"


# --- what isn't in the export ---


def test_what_telegram_left_out_is_counted_and_the_owner_hears_why(move: Move) -> None:
    move.export.sends(OWEN, OWEN, 105, LATER, "photo")
    move.export.sends(OWEN, OWEN, 106, LATER, "photo", PNG)
    move.save()
    move.run("list")
    move.owner_checks()
    said = move.run("fill")
    assert "1 attachments are stored" in said and "1 are not in the export" in said
    for step in ("two", "rest"):
        move.run(step)
    harness = move.start()
    assert "before I was connected" in asks_about(harness, 105)["problem"]
    assert "Forward it to me here" in harness.told[-1] and harness.telegram.downloads == []


def test_a_file_above_20_mb_stays_out(move: Move) -> None:
    move.export.sends(OWEN, OWEN, 105, LATER, "video", MP4 + bytes(LARGEST), SMALL)
    move.fill()
    assert "1 stay out, because they are larger than 20 MB" in move.printed
    assert set(on_disk(move)) == {"105-preview"}
    assert "larger than 20 MB" in asks_about(move.start(), 105)["note"]


# --- how much comes in ---


def test_after_a_stop_in_the_middle_of_a_chat_the_same_step_does_the_rest(
    move: Move, monkeypatch: pytest.MonkeyPatch
) -> None:
    for number in (105, 106):
        move.export.sends(OWEN, OWEN, number, LATER, "photo", PNG)
    move.save()
    move.run("list")
    move.owner_checks()
    real, count = decryption.EncryptedExport.content, 0

    def stops(*args: Any) -> bytes | None:
        nonlocal count
        count += 1
        if count == 2:
            raise KeyboardInterrupt
        return real(*args)

    with monkeypatch.context() as patch:
        patch.setattr(decryption.EncryptedExport, "content", stops)
        assert "Stopped" in move.run("fill")
    assert len(on_disk(move)) == 1
    assert "2 attachments are stored" in move.run("fill") and len(on_disk(move)) == 2


# --- they stay as long as their message ---


@pytest.fixture
def harness(move: Move) -> Harness:
    """The app runs, and Owen sent three things before it did."""
    move.export.sends(OWEN, OWEN, 105, LATER, "photo", PNG, text="mine")
    move.export.sends(OWEN, OWEN, 106, LATER, "video", MP4, SMALL)
    move.export.sends(OWEN, OWEN, 107, LATER, "photo", JPG)
    move.fill()
    return move.start()


def test_a_deletion_of_the_message_deletes_the_file_and_what_claude_got_of_it(move: Move, harness: Harness) -> None:
    path = Path(asks_about(harness, 107)["path"])
    assert path.read_bytes() == JPG
    harness.deletes(changes(harness, OWEN, 107))
    harness.settle()
    assert set(on_disk(move)) == {"105", "106", "106-preview"} and not path.exists()


def test_an_edit_of_the_attachment_deletes_the_file_and_the_new_one_comes_from_telegram(
    move: Move, harness: Harness
) -> None:
    now = harness.file(PNG + b"NEW")
    now["photo"][0]["file_size"] = len(PNG) + 3
    harness.push("edited_business_message", changes(harness, OWEN, 105, caption="mine", **now))
    harness.settle()
    assert set(on_disk(move)) == {"106", "106-preview", "107"}
    assert Path(asks_about(harness, 105)["path"]).read_bytes() == PNG + b"NEW"


# --- an export can have anything in it ---


@pytest.mark.parametrize(
    "path",
    ["../02_Owen Fakename/photos/secret.jpg", "../../../../host/secret.jpg"],
)
def test_a_path_leads_only_to_a_file_of_the_same_chat_in_the_list_of_the_export(move: Move, path: str) -> None:
    move.export.chat(OWEN).files["photos/secret.jpg"] = b"\xff\xd8\xffPRIVATE-FILE"
    (move.host / "secret.jpg").write_text("PRIVATE-FILE")
    own = move.export.sends(MIRA, MIRA, 111, "2026-12-25 10:00", "photo", PNG)
    said = move.export.chats[MIRA].said[-1]
    said.text = said.text.replace(own, path)
    move.fill()
    assert "1 are not in the export" in move.printed and on_disk(move, MIRA) == {}


def test_a_name_with_odd_signs_is_only_shown(move: Move) -> None:
    name = "../../../..\\x\x1b[2J\u202e<b>\n%2e.sh"
    move.export.sends(OWEN, OWEN, 105, LATER, "file", b"echo hi", name=name)
    move.fill()
    assert on_disk(move) == {"105": b"echo hi"}
    file = asks_about(move.start(), 105)
    assert Path(file["path"]).name == "1.txt"
    assert not (move.data / f"chats/{OWEN}/attachments/105").stat().st_mode & 0o177


def test_private_details_in_a_name_dont_come_in(move: Move) -> None:
    move.export.sends(OWEN, OWEN, 105, LATER, "file", PDF, name="Owen Fakename +47 9123 4567.pdf")
    move.fill()
    assert asks_about(move.start(), 105)["name"] == "Owen [surname removed] [number removed].pdf"


@pytest.mark.parametrize("says_so_many", [1, len(PDF) + 1])
def test_a_file_that_is_larger_or_smaller_than_it_says_stays_out(move: Move, says_so_many: int) -> None:
    move.export.sizes[PDF] = says_so_many
    move.export.sends(OWEN, OWEN, 105, LATER, "file", PDF, name="a.pdf")
    move.export.sends(OWEN, OWEN, 106, LATER, "photo", PNG)
    move.fill()
    assert set(on_disk(move)) == {"106"} and "1 stay out" in move.printed


def test_a_link_in_an_export_is_not_followed(move: Move, tmp_path: Path) -> None:
    """The place it leads to can have the right content, and still nobody meant it to come in."""
    move.export.sends(OWEN, OWEN, 105, LATER, "photo", PNG)
    move.save()
    paths = [path for path in (move.place / "data").rglob("*.js") if INDEX_ID not in path.name]
    newest = [path for path in paths if len(path.read_text()) < 200]
    assert newest
    for path in newest:
        path.rename(tmp_path / path.name)
        path.symlink_to(tmp_path / path.name)
    move.run("list")
    move.owner_checks()
    assert "0 attachments are stored" in move.run("fill") and on_disk(move) == {}


@pytest.mark.parametrize("number", ["import:2002/../2002/105", "import:2002/run.lock"])
def test_a_number_in_another_form_never_names_a_file_on_the_disk(harness: Harness, number: str) -> None:
    """Only the import writes the right one. Telegram has none with a colon."""
    its = {"file_id": number, "file_unique_id": "x", "file_name": "a.txt"}
    harness.push("business_message", changes(harness, MIRA, 900, document=its))
    harness.settle()
    assert "path" not in asks_about(harness, 900, person=MIRA) and harness.telegram.downloads == [number]
