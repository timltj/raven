"""What the import refuses, before anything is stored: an export that isn't whole, or that doesn't fit."""

import os
import sys
from collections.abc import Callable
from pathlib import Path

import pytest

from tests.raven.fake_telegram import OWNER
from tests.raven.world import MIRA, OWEN, PRIYA
from tests.raven_import.made_up import INDEX_ID, MEDIA_ID, PASSWORD, Chat, Move, encrypt

FIRST_PAGE = f"{1:016x}"


def refuses(move: Move, step: str = "list") -> str:
    """The step stores nothing and says why."""
    before = move.stored()
    said = move.run(step)
    assert "REFUSED" in said and "because of a" not in said
    assert move.stored() == before
    return said


def _change(path: Path) -> None:
    text = path.read_text()
    middle = len(text) // 2
    path.write_text(text[:middle] + ("A" if text[middle] != "A" else "B") + text[middle + 1 :])


def _swap(path: Path) -> None:
    path.write_text(path.with_name(path.name.replace(".1.js", ".0.js")).read_text())


def _cut(path: Path) -> None:
    path.write_text(path.read_text()[:-9])


@pytest.mark.parametrize("damage", [_change, _swap, _cut, Path.unlink, lambda path: path.write_text("")])
@pytest.mark.parametrize("file_id", [FIRST_PAGE, INDEX_ID])
def test_an_export_with_a_damaged_or_missing_part_is_refused(
    move: Move, damage: Callable[[Path], object], file_id: str
) -> None:
    move.export.part_size = 40
    move.save()
    damage(move.place / "data" / file_id[:2] / f"{file_id}.1.js")
    assert "cut off or damaged" in refuses(move)


def test_a_missing_photo_shows_that_the_export_is_cut(move: Move) -> None:
    move.save()
    (move.place / f"data/ee/{MEDIA_ID}.0.js").unlink()
    assert "cut off" in refuses(move)


def test_an_export_that_was_cut_after_the_list_is_refused_too(move: Move) -> None:
    move.save()
    move.run("list")
    move.owner_checks()
    (move.place / f"data/00/{FIRST_PAGE}.0.js").unlink()
    assert "cut off" in refuses(move, "fill")


@pytest.mark.parametrize("start", [None, "", "<html></html>", '<script id="tgx-config">[]</script>'])
def test_a_folder_that_is_no_export_is_refused(move: Move, start: str | None) -> None:
    move.save()
    first = move.place / "Telegram Export.html"
    first.unlink() if start is None else first.write_text(start)
    assert "no export" in refuses(move)


@pytest.mark.parametrize("index", [{"files": [["messages.html"]]}, {"files": []}, [1]])
def test_an_index_in_an_unknown_form_is_refused(move: Move, index: object) -> None:
    move.save()
    encrypt(move.place.with_name("other"), {}, index=index)
    move.place = move.place.with_name("other")
    refuses(move)


def test_a_wrong_password_is_refused(move: Move) -> None:
    move.save()
    said = move.command(*move.arguments("list"), typed=f"{move.place}\nPRIVATE wrong\n")
    assert "password doesn't open" in said and not move.people.exists()
    assert "REFUSED" in move.command(*move.arguments("list"), typed="")


def test_an_export_whose_chats_count_their_messages_on_their_own_is_refused(move: Move) -> None:
    """Telegram has one row of numbers for all private chats of an account, and the bot gets those. With others, an edit
    or a deletion would hit another message."""
    for chat in move.export.chats.values():
        for number, each in enumerate(chat.said, start=1):
            each.number = number
    move.save()
    assert "same number" in refuses(move)


def test_two_chats_with_one_id_are_refused(move: Move) -> None:
    move.save()
    move.run("list")
    move.owner_checks()
    move.export.chats[77] = Chat("Owen Fakename", {OWEN: "Owen Fakename"})
    move.export.says(77, OWEN, 120, "2026-12-21 10:00", "x")
    move.export.says(77, OWNER, 121, "2026-12-21 10:00", "y")
    move.save()
    assert "same id" in refuses(move, "fill")


@pytest.mark.parametrize("step", ["fill", "again"])
def test_another_export_never_mixes_with_the_one_that_came_in(move: Move, step: str) -> None:
    """Its chats would stay beside those of the first one, and the end would delete only one of the two."""
    move.fill()
    before = move.stored()
    move.export.id = b"y" * 16
    move.save()
    assert "another export" in move.run(step, which="all")
    assert move.stored() == before


# --- whose export it is ---


def test_the_owner_is_the_one_who_wrote_in_every_chat(move: Move) -> None:
    """The export doesn't say who made it. In a chat with another title than the name of the person, that isn't clear."""
    odd = move.export.chat(PRIYA, "Another Title")
    odd.names = {PRIYA: "Priya Madeupname"}
    move.export.says(PRIYA, PRIYA, 120, "2026-12-25 10:00", "x")
    move.export.says(PRIYA, OWNER, 121, "2026-12-25 10:00", "y")
    move.fill()
    assert move.given(MIRA)[:2] == [("person", "hey PRIVATE-A"), ("owner", "yo PRIVATE-B")]
    assert "Priya" not in move.people.read_text()


def test_an_export_that_doesnt_show_its_owner_is_refused(move: Move) -> None:
    """With one chat that has the name of neither, either of the two can be the owner."""
    del move.export.chats[MIRA]
    move.export.chats[OWEN].title = "Another Title"
    move.save()
    assert "which account in the export is yours" in refuses(move)


def test_two_accounts_that_fit_equally_often_are_refused(move: Move) -> None:
    """Such as in a group of two that has the owner's name. A guess could turn who wrote what around, in all chats."""
    move.export.chats[OWEN].title = "Theo Ownsurname"
    move.save()
    assert "which account in the export is yours" in refuses(move)


@pytest.mark.parametrize("where", ["one chat", "all chats"])
def test_the_owner_is_known_without_their_photo_too(move: Move, where: str) -> None:
    """Telegram can miss a photo in one chat, and an owner can have none. Then only their name says who wrote."""
    move.export.owner_has_no_photo_in = {MIRA} if where == "one chat" else {MIRA, OWEN}
    move.fill()
    assert move.given(MIRA) == [("person", "hey PRIVATE-A"), ("owner", "yo PRIVATE-B"), ("person", "u free? PRIVATE-C")]


def test_an_error_never_quotes_what_was_typed_or_read(move: Move) -> None:
    """The fixture `move` looks for private words in all that was printed."""
    assert "REFUSED" in move.command("list", str(move.place))
    assert "REFUSED" in move.command("PRIVATE")
    move.save()
    move.host.rmdir()
    move.host.write_text("a file in the way")
    assert "Error at" in move.run("list")


def test_nothing_decrypted_touches_the_disk_but_the_list(move: Move) -> None:
    """And no photo is ever decrypted: its part has a wrong check sum, and nobody notices."""
    move.save()
    _change(move.place / f"data/ee/{MEDIA_ID}.0.js")
    written, watching = [], True

    def watch(event: str, args: tuple[object, ...]) -> None:
        if watching and event == "open" and isinstance(args[0], str) and isinstance(args[2], int):
            written.extend([args[0]] if args[2] & (os.O_WRONLY | os.O_RDWR | os.O_CREAT) else [])

    sys.addaudithook(watch)  # A hook can't be removed, only turned off.
    try:
        assert "REFUSED" not in move.run("list")
    finally:
        watching = False
    assert [Path(path).name for path in written] == [".people.txt.new"] and "PRIVATE" not in move.stored()


def test_the_password_and_the_folder_are_no_arguments(move: Move) -> None:
    assert PASSWORD not in " ".join(
        part for step in ("list", "fill", "again", "finish") for part in move.arguments(step)
    )
