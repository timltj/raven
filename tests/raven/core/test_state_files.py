"""The small files with the state: a bug can't write a field that nobody ever reads."""

import os
from collections.abc import Callable
from pathlib import Path

import pytest

from raven.agent.files import FilesState
from raven.chats.chats import Chats
from raven.core.app_state import AppState
from raven.core.files import StateFile, write_whole
from raven.core.log import Log


def of_the_app(data: Path) -> Callable[..., object]:
    return AppState(data).change


def of_the_agent(data: Path) -> Callable[..., object]:
    return StateFile(data / "files.json", FilesState()).change


def of_a_chat(data: Path) -> Callable[..., object]:
    app = AppState(data)
    chats = Chats(data, app, 200, Log(lambda line: None, lambda: 0, app.now.secret))
    chats.know(2001, "Mira", "", None)
    return lambda **values: chats.change(2001, **values)


@pytest.mark.parametrize("make", [of_the_app, of_the_agent, of_a_chat])
def test_a_field_that_does_not_exist_is_refused_and_nothing_is_written(
    tmp_path: Path, make: Callable[[Path], Callable[..., object]]
) -> None:
    change = make(tmp_path)
    before = {path: path.read_bytes() for path in tmp_path.rglob("*.json")}
    with pytest.raises(TypeError, match="seesion"):
        change(seesion=None)
    assert {path: path.read_bytes() for path in tmp_path.rglob("*.json")} == before


def test_a_damaged_state_starts_anew_and_says_so(tmp_path: Path) -> None:
    (tmp_path / "state.json").write_text("{")
    file = StateFile(tmp_path / "state.json", FilesState())
    assert file.was_damaged and file.now == FilesState() and (tmp_path / "state.json.damaged").exists()


@pytest.mark.parametrize("planted", ["link", "hard link", "pipe"])
def test_a_write_never_goes_through_something_that_was_planted_for_it(tmp_path: Path, planted: str) -> None:
    """Claude can write in the folder of the agent, whose own files are beside it."""
    (outside := tmp_path / "outside.txt").write_text("of another chat")
    (folder := tmp_path / "folder").mkdir()
    for name in ("stickers.txt", ".stickers.txt.new"):
        if planted == "link":
            (folder / name).symlink_to(outside)
        elif planted == "hard link":
            (folder / name).hardlink_to(outside)
        else:
            os.mkfifo(folder / name)
    write_whole(folder / "stickers.txt", "a cat")
    assert outside.read_text() == "of another chat"
    assert (folder / "stickers.txt").read_text() == "a cat" and not (folder / "stickers.txt").is_symlink()
    assert [each.name for each in folder.iterdir()] == ["stickers.txt"]
