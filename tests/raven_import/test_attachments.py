"""The attachments of an export: what comes in, what stays out, and that the bot can open them. Anyone can have sent
them, so their names and sizes are data of a stranger."""

from pathlib import Path
from typing import Any

import pytest

from raven_import import sealed
from tests.raven.agent.test_files import seen
from tests.raven.made_up_files import JPG, MP4, PDF, PNG, TGS, WEBP, small_jpeg, word
from tests.raven.world import MIRA, OWEN, World
from tests.raven_import.made_up import INDEX_ID, Move

Json = dict[str, Any]
LATER = "2026-12-21 11:00"
LARGEST = 20 * 1024 * 1024
SMALL = small_jpeg(9, 9)


def on_disk(move: Move, person: int = OWEN) -> dict[str, bytes]:
    folder = move.data / f"chats/{person}/attachments"
    return {path.name: path.read_bytes() for path in folder.iterdir()} if folder.exists() else {}


def asks_about(world: World, number: int, person: int = OWEN) -> Json:
    """The owner asks about a message, and this is what Claude gets."""
    return seen(world, person, number)


def changes(world: World, person: int, number: int, **content: Any) -> Json:
    """A message of the export, as Telegram has it now."""
    return {**world.message(person, person, **content), "message_id": number}


# --- the way of each kind ---


def test_a_draft_sees_a_photo_of_the_export(move: Move) -> None:
    move.export.sends(MIRA, MIRA, 111, "2026-12-26 09:00", "photo", PNG, text="look at this!!")
    move.fill()
    world = move.start()
    [file] = world.claude.requests[0].data["attachments"]
    assert (file["number"], file["kind"]) == (111, "image")
    assert (world.agent.folder / f"files/{MIRA}/111/1.png").read_bytes() == PNG
    assert world.telegram.downloads == []
    assert world.claude.requests[0].data["messages"][-1]["text"] == "[photo] look at this!!"


@pytest.mark.parametrize(
    ("kind", "content", "name", "is_a"),
    [
        ("photo", JPG, "", "image"),
        ("sticker", WEBP, "", "image"),
        ("file", PDF, "homework.pdf", "pdf"),
        ("file", b"just words", "notes.txt", "text"),
    ],
)
def test_claude_gets_an_image_a_pdf_and_a_text_as_they_are(
    move: Move, kind: str, content: bytes, name: str, is_a: str
) -> None:
    move.export.sends(OWEN, OWEN, 105, LATER, kind, content, name=name)
    move.fill()
    world = move.start()
    file = asks_about(world, 105)
    assert file["kind"] == is_a and Path(file["path"]).read_bytes() == content and file.get("name", "") == name
    assert world.telegram.downloads == [] and world.told[-1] == "I looked."


def test_an_office_file_is_opened_only_in_the_agent(move: Move) -> None:
    content = word("Dear Sam")
    move.export.sends(OWEN, OWEN, 105, LATER, "file", content, SMALL, name="letter.docx")
    move.fill()
    world = move.start()
    assert on_disk(move)["105"] == content  # As it was, so nothing has opened it.
    assert asks_about(world, 105)["kind"] == "word"


@pytest.mark.parametrize(("kind", "label"), [("video", "video"), ("gif", "GIF"), ("video message", "video message")])
@pytest.mark.parametrize("has_preview", [True, False])
def test_the_label_says_which_kind_it_is(move: Move, kind: str, label: str, has_preview: bool) -> None:
    preview = SMALL if has_preview else None
    move.export.sends(MIRA, MIRA, 111, "2026-12-25 09:30", kind, MP4, preview, about="1:02:03", text="ha")
    move.export.sends(MIRA, MIRA, 112, "2026-12-25 09:31", kind, None, preview, text="ha")
    move.fill()
    assert move.given(MIRA)[-2:] == [("person", f"[{label}] ha")] * 2


def test_the_length_of_a_video_and_the_title_of_a_song_come_in(move: Move) -> None:
    move.export.sends(OWEN, OWEN, 105, LATER, "video message", MP4, SMALL, about="0:42")
    move.export.sends(OWEN, OWEN, 106, LATER, "song", b"ID3", name="The Made-Ups – Hills", about="3 MB")
    move.export.sends(OWEN, OWEN, 107, LATER, "voice message", b"OggS", about="1:02:03")
    move.fill()
    world = move.start()
    assert asks_about(world, 105)["length"] == "0:42"
    song = asks_about(world, 106)
    assert song["title"] == "The Made-Ups – Hills" and "can't listen" in song["problem"]
    assert asks_about(world, 107)["length"] == "1:02:03"
    assert set(on_disk(move)) == {"105", "105-preview"}  # Nobody can listen to the others.


def test_an_animated_sticker_shows_its_preview(move: Move) -> None:
    move.export.sends(OWEN, OWEN, 105, LATER, "sticker", TGS, SMALL)
    move.fill()
    file = asks_about(move.start(), 105)
    assert "only Telegram's apps" in file["note"] and Path(file["path"]).read_bytes() == SMALL


# --- what isn't in the export ---


@pytest.mark.parametrize("kind", ["photo", "video", "gif", "video message", "sticker", "file"])
def test_what_telegram_left_out_is_counted_and_the_owner_hears_why(move: Move, kind: str) -> None:
    move.export.sends(OWEN, OWEN, 105, LATER, kind)
    move.export.sends(OWEN, OWEN, 106, LATER, "photo", PNG)
    move.save()
    move.run("list")
    move.owner_checks()
    said = move.run("fill")
    assert "1 attachments are stored" in said and "1 are not in the export" in said
    for step in ("two", "rest"):
        move.run(step)
    world = move.start()
    assert "before I was connected" in asks_about(world, 105)["problem"]
    helps = "Send me a screenshot" if kind == "sticker" else "Forward it to me here"
    assert helps in world.told[-1] and world.telegram.downloads == []


@pytest.mark.parametrize("kind", ["video", "gif", "video message", "sticker", "file"])
def test_of_what_telegram_left_out_the_preview_comes_in(move: Move, kind: str) -> None:
    move.export.sends(OWEN, OWEN, 105, LATER, kind, None, SMALL)
    move.fill()
    assert "1 are not in the export" in move.printed
    file = asks_about(move.start(), 105)
    assert "only its small preview" in file["note"] and Path(file["path"]).read_bytes() == SMALL


def test_a_file_above_20_mb_stays_out(move: Move) -> None:
    move.export.sends(OWEN, OWEN, 105, LATER, "video", MP4 + bytes(LARGEST), SMALL)
    move.export.sends(OWEN, OWEN, 106, LATER, "file", PDF + bytes(LARGEST - len(PDF)), name="a.pdf")
    move.fill()
    assert "1 stay out, because they are larger than 20 MB" in move.printed
    assert set(on_disk(move)) == {"105-preview", "106"}
    assert "larger than 20 MB" in asks_about(move.start(), 105)["note"]


# --- how much comes in ---


def test_only_the_attachments_of_the_messages_that_the_app_keeps_come_in(move: Move) -> None:
    move.settings["MESSAGES_KEPT"] = "20"
    for number in range(200, 230):
        move.export.sends(OWEN, OWEN, number, "2026-12-22 10:00", "photo", PNG)
    move.fill()
    assert "20 attachments are stored" in move.printed
    assert set(on_disk(move)) == {str(number) for number in range(210, 230)}


def test_nothing_comes_in_of_someone_who_stays_out(move: Move) -> None:
    move.export.sends(OWEN, OWEN, 105, LATER, "file", b"PRIVATE-FILE", name="PRIVATE.txt")
    move.fill("Owen")
    assert "PRIVATE-FILE" not in move.stored() and "PRIVATE.txt" not in move.stored()


def test_after_a_stop_in_the_middle_of_a_chat_the_same_step_does_the_rest(
    move: Move, monkeypatch: pytest.MonkeyPatch
) -> None:
    for number in (105, 106, 107):
        move.export.sends(OWEN, OWEN, number, LATER, "photo", PNG)
    move.save()
    move.run("list")
    move.owner_checks()
    real, count = sealed.Sealed.content, 0

    def stops(*args: Any) -> bytes | None:
        nonlocal count
        count += 1
        if count == 2:
            raise KeyboardInterrupt
        return real(*args)

    with monkeypatch.context() as patch:
        patch.setattr(sealed.Sealed, "content", stops)
        assert "Stopped" in move.run("fill")
    assert len(on_disk(move)) == 1
    assert "3 attachments are stored" in move.run("fill") and len(on_disk(move)) == 3


# --- they stay as long as their message ---


@pytest.fixture
def world(move: Move) -> World:
    """The app runs, and Owen sent three things before it did."""
    move.export.sends(OWEN, OWEN, 105, LATER, "photo", PNG, text="mine")
    move.export.sends(OWEN, OWEN, 106, LATER, "video", MP4, SMALL)
    move.export.sends(OWEN, OWEN, 107, LATER, "photo", JPG)
    move.fill()
    return move.start()


def test_they_stay_after_a_restart_and_after_new_messages(move: Move, world: World) -> None:
    world.start()
    world.writes(OWEN, "hey")
    world.settle()
    assert set(on_disk(move)) == {"105", "106", "106-preview", "107"}


def test_a_deletion_of_the_message_deletes_the_file_and_what_claude_got_of_it(move: Move, world: World) -> None:
    path = Path(asks_about(world, 107)["path"])
    assert path.read_bytes() == JPG
    world.deletes(changes(world, OWEN, 107))
    world.settle()
    assert set(on_disk(move)) == {"105", "106", "106-preview"} and not path.exists()


def test_an_edit_of_the_attachment_deletes_the_file_and_the_new_one_comes_from_telegram(
    move: Move, world: World
) -> None:
    now = world.file(PNG + b"NEW")
    now["photo"][0]["file_size"] = len(PNG) + 3
    world.push("edited_business_message", changes(world, OWEN, 105, caption="mine", **now))
    world.settle()
    assert set(on_disk(move)) == {"106", "106-preview", "107"}
    assert Path(asks_about(world, 105)["path"]).read_bytes() == PNG + b"NEW"


def test_an_edit_of_the_words_deletes_the_file_too(move: Move, world: World) -> None:
    now = world.file(PNG)
    now["photo"][0]["file_size"] = len(PNG)
    world.push("edited_business_message", changes(world, OWEN, 105, caption="yours", **now))
    world.settle()
    assert "105" not in on_disk(move) and Path(asks_about(world, 105)["path"]).read_bytes() == PNG


def test_an_edit_that_changes_nothing_keeps_it(move: Move, world: World) -> None:
    """Telegram also reports those, such as after a reaction."""
    now = world.file(PNG)
    now["photo"][0]["file_size"] = len(PNG)
    world.push("edited_business_message", changes(world, OWEN, 105, caption="mine", **now))
    world.settle()
    assert "105" in on_disk(move) and world.events("message_edited") == []


def test_the_file_goes_with_the_oldest_message(move: Move) -> None:
    move.settings["MESSAGES_KEPT"] = "20"
    for number in range(200, 220):
        move.export.sends(OWEN, OWEN, number, "2026-12-22 10:00", "photo", PNG)
    move.fill()
    world = move.start()
    world.settings = {"MESSAGES_KEPT": "20"}
    world.start()
    world.writes(OWEN, "hey")
    world.settle()
    assert set(on_disk(move)) == {str(number) for number in range(201, 220)}


def test_they_go_with_the_chat(move: Move, world: World) -> None:
    world.deletes(*(changes(world, OWEN, number) for number in (103, 104, 105, 106, 107)))
    world.settle()
    assert not (move.data / f"chats/{OWEN}").exists()


# --- an export can have anything in it ---


@pytest.mark.parametrize(
    "path",
    [
        "../02_Owen Fakename/photos/secret.jpg",
        "../../../../host/secret.jpg",
        "/etc/passwd",
        "photos/./secret.jpg",
        "https://example.com/secret.jpg",
        "photos/author_2002.jpg/../secret.jpg",
        "",
    ],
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


@pytest.mark.parametrize("says_so_many", [1, len(PDF) + 1, 0, 10**15])
def test_a_file_that_is_larger_or_smaller_than_it_says_stays_out(move: Move, says_so_many: int) -> None:
    move.export.sizes[PDF] = says_so_many
    move.export.sends(OWEN, OWEN, 105, LATER, "file", PDF, name="a.pdf")
    move.export.sends(OWEN, OWEN, 106, LATER, "photo", PNG)
    move.fill()
    assert set(on_disk(move)) == {"106"} and "1 stay out" in move.printed


def test_a_file_that_says_that_it_is_small_is_never_read_whole(move: Move) -> None:
    large = MP4 + bytes(LARGEST)
    move.export.sizes[large] = 1000
    move.export.part_size = 1 << 16
    move.export.sends(OWEN, OWEN, 105, LATER, "video", large)
    move.fill()
    assert on_disk(move) == {} and "1 stay out, because they are damaged" in move.printed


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


def test_a_damaged_attachment_stops_nothing(move: Move) -> None:
    move.export.sends(OWEN, OWEN, 105, LATER, "file", b"MADE-UP" * 1000, name="a.txt")
    move.export.sends(OWEN, OWEN, 106, LATER, "photo", PNG)
    move.save()
    large = [path for path in (move.place / "data").rglob("*.js") if 9000 < len(path.read_text()) < 9700]
    assert len(large) == 1
    large[0].write_text(large[0].read_text().replace("A", "B"))
    move.run("list")
    move.owner_checks()
    assert "1 stay out, because they are damaged" in move.run("fill") and set(on_disk(move)) == {"106"}


@pytest.mark.parametrize("number", ["import:2002/../2002/105", "import:/", "import:2002/105\n", "import:2002/run.lock"])
def test_a_number_in_another_form_never_names_a_file_on_the_disk(world: World, number: str) -> None:
    """Only the import writes the right one. Telegram has none with a colon."""
    its = {"file_id": number, "file_unique_id": "x", "file_name": "a.txt"}
    world.push("business_message", changes(world, MIRA, 900, document=its))
    world.settle()
    assert "path" not in asks_about(world, 900, person=MIRA) and world.telegram.downloads == [number]


def test_the_words_of_a_forwarded_message_arent_the_owners(move: Move) -> None:
    text = '<div class="forwarded_from details">Forwarded from Mira</div><div class="text">\nnot mine\n</div>'
    move.export.says(OWEN, 1001, 105, LATER, text)
    move.fill()
    world = move.start()
    world.draft("ok", person=OWEN, text="NEW")
    given = [each for request in world.claude.requests for each in request.data["messages"]]
    assert ["owner, not their words"] == [each["by"] for each in given if each["text"] == "not mine"]
