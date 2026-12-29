"""The last step deletes the export and all that the import left, and only that."""

import shutil
from collections.abc import Callable
from pathlib import Path

import pytest

from tests.raven.fake_telegram import OWNER
from tests.raven.world import MIRA_TWO, PRIYA
from tests.raven_import.made_up import Move, encrypt


@pytest.fixture
def done(move: Move) -> Move:
    """Everything is in the new volume, and the owner can look at the memories."""
    move.fill()
    return move


def test_it_deletes_the_export_the_list_and_the_notes(done: Move) -> None:
    (done.people.parent / "people.txt~").write_text("a copy of an editor")
    (done.place / ".DS_Store").touch()
    assert "REFUSED" not in done.run("finish", which="yes")
    assert not done.place.exists() and list(done.host.iterdir()) == []
    assert {path.name for path in done.data.iterdir()} == {"app.json", "chats", "run.lock", "shared", "version"}
    before = done.stored()
    assert "REFUSED" in done.run("rest") and done.stored() == before


def test_it_works_while_the_new_app_runs(done: Move) -> None:
    done.start().draft("ok")
    assert "REFUSED" not in done.run("finish", which="yes") and not done.place.exists()


def test_an_owner_who_starts_the_app_without_the_reading_can_still_finish(move: Move) -> None:
    """Nothing can come in or be read any more, so nothing needs the export."""
    move.save()
    move.run("list")
    move.owner_checks()
    move.run("fill")
    assert "not read yet" in move.run("finish", which="yes") and (move.place / "data").is_dir()
    move.start()
    assert "REFUSED" not in move.run("finish", which="yes") and not move.place.exists()


@pytest.mark.parametrize("answer", ["", "no", "y", "yes?"])
def test_without_the_owners_yes_it_deletes_nothing(done: Move, answer: str) -> None:
    before = done.stored()
    assert "REFUSED" in done.run("finish", which=answer)
    assert done.stored() == before and (done.place / "data").is_dir()


@pytest.mark.parametrize("step", ["list", "fill", "two"])
def test_before_every_chat_is_read_it_deletes_nothing(move: Move, step: str) -> None:
    for person, number in ((PRIYA, 120), (MIRA_TWO, 130)):  # Only two are read at first.
        move.export.says(person, person, number, "2026-12-24 10:00", "x")
        move.export.says(person, OWNER, number + 1, "2026-12-24 10:01", "y")
    move.save()
    for each in ("list", "fill", "two"):
        move.run(each)
        if each == "list":
            move.owner_checks()
        if each == step:
            break
    assert "REFUSED" in move.run("finish", which="yes")
    assert move.people.exists() and (move.place / "data").is_dir()


def test_it_refuses_a_folder_that_is_no_export(done: Move) -> None:
    export = done.place
    done.place = done.folder  # Such as the folder around it.
    assert "REFUSED" in done.run("finish", which="yes")
    done.place = done.folder / "nothing"
    assert "REFUSED" in done.run("finish", which="yes")
    done.place = export
    for extra in (export / "my thesis.txt", export / "data/notes.txt", export / "data/00/photo.jpg"):
        extra.write_text("keep me")
        assert "REFUSED" in done.run("finish", which="yes") and extra.exists() and done.people.exists()
        extra.unlink()
    (export / "data/ab").symlink_to(done.folder)
    assert "something that an export doesn't have" in done.run("finish", which="yes") and (export / "data").is_dir()


def test_it_refuses_another_export(done: Move) -> None:
    done.place = done.folder / "other"
    encrypt(done.place, {"chats/1_x/messages.html": "x"}, export_id=b"y" * 16)
    assert "REFUSED" in done.run("finish", which="yes") and (done.place / "data").is_dir()


def test_after_a_stop_it_does_the_rest(done: Move, monkeypatch: pytest.MonkeyPatch) -> None:
    def stops(*_: object, **__: object) -> None:
        raise KeyboardInterrupt

    with monkeypatch.context() as patch:
        patch.setattr("raven_import.people_list.shutil.rmtree", stops)
        assert "Stopped" in done.run("finish", which="yes")
    assert "REFUSED" not in done.run("finish", which="yes")
    assert not done.place.exists() and not done.people.exists() and not (done.data / "import.json").exists()


def test_after_a_stop_in_the_middle_of_the_export_it_does_the_rest(done: Move, monkeypatch: pytest.MonkeyPatch) -> None:
    def stops(*_: object) -> None:
        raise KeyboardInterrupt

    with monkeypatch.context() as patch:
        patch.setattr("pathlib.Path.rmdir", stops)
        assert "Stopped" in done.run("finish", which="yes")
    assert "REFUSED" not in done.run("finish", which="yes") and not done.place.exists()


def test_after_a_stop_at_any_moment_it_can_finish(done: Move, monkeypatch: pytest.MonkeyPatch) -> None:
    """Also if the folder is gone already. The script then gives a path at which nothing is."""
    kept, stops = done.folder / "kept", 0
    for name in ("data", "host"):
        shutil.copytree(done.folder / {"data": "new", "host": "host"}[name], kept / name)
    for nth in range(1, 60):
        for name, place in (("data", done.data), ("host", done.host)):
            shutil.rmtree(place)
            shutil.copytree(kept / name, place)
        done.export.write(done.place)
        left = [nth]
        with monkeypatch.context() as patch:
            for owner, method in ((Path, "unlink"), (Path, "rmdir"), (Path, "replace"), (shutil, "rmtree")):
                patch.setattr(owner, method, _stops(getattr(owner, method), left))
            done.run("finish", which="yes")
        if left[0] > 0:
            break
        stops += 1
        if (done.data / "import.json").exists():  # Else it was already done.
            assert "REFUSED" not in done.run("finish", which="yes"), nth
        assert not done.place.exists() and not done.people.exists() and not (done.data / "import.json").exists()
    assert stops > 8


def _stops(real: Callable[..., object], left: list[int]) -> Callable[..., object]:
    """The step ends right after the call that brings `left` to 0."""

    def call(*args: object, **options: object) -> object:
        result = real(*args, **options)
        left[0] -= 1
        if left[0] == 0:
            raise KeyboardInterrupt
        return result

    return call


def test_a_wrong_folder_never_counts_as_an_export_that_is_gone(done: Move) -> None:
    export, done.place = done.place, done.folder / "typo"
    assert "REFUSED" in done.run("finish", which="yes")
    assert (export / "data").is_dir() and done.people.exists()


def test_a_chat_that_is_to_be_read_again_holds_it_up(done: Move) -> None:
    assert "REFUSED" not in done.run("again", which="all")
    assert "REFUSED" in done.run("finish", which="yes") and (done.place / "data").is_dir()


def test_after_the_last_step_no_other_export_comes_in(done: Move) -> None:
    done.run("finish", which="yes")
    done.save()
    done.run("list")
    done.owner_checks()
    before = done.stored()
    assert "import is over" in done.run("fill") and done.stored() == before


def test_an_empty_folder_that_cannot_go_is_said(done: Move) -> None:
    """In a container, the folder itself is a mount."""
    done.folder.chmod(0o500)
    try:
        said = done.run("finish", which="yes")
    finally:
        done.folder.chmod(0o700)
    assert "folder is still there" in said and list(done.place.iterdir()) == []
