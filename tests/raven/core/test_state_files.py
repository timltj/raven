"""The small files with the state: a bug can't write a field that nobody ever reads."""

from pathlib import Path

import pytest

from raven.agent.attachments import FilesState
from raven.core.storage import StateFile, write_whole


def test_a_field_that_does_not_exist_is_refused_and_nothing_is_written(tmp_path: Path) -> None:
    with pytest.raises(TypeError, match="seesion"):
        StateFile(tmp_path / "state.json", FilesState()).change(seesion=None)
    assert list(tmp_path.iterdir()) == []


def test_a_damaged_state_starts_anew_and_says_so(tmp_path: Path) -> None:
    (tmp_path / "state.json").write_text("{")
    file = StateFile(tmp_path / "state.json", FilesState())
    assert file.was_damaged and file.now == FilesState() and (tmp_path / "state.json.damaged").exists()


@pytest.mark.parametrize("planted", ["link", "hard link"])
def test_a_write_never_goes_through_something_that_was_planted_for_it(tmp_path: Path, planted: str) -> None:
    """Claude can write in the folder of the agent, whose own files are beside it."""
    (outside := tmp_path / "outside.txt").write_text("of another chat")
    (folder := tmp_path / "folder").mkdir()
    for name in ("stickers.txt", ".stickers.txt.new"):
        if planted == "link":
            (folder / name).symlink_to(outside)
        else:
            (folder / name).hardlink_to(outside)
    write_whole(folder / "stickers.txt", "a cat")
    assert outside.read_text() == "of another chat"
    assert (folder / "stickers.txt").read_text() == "a cat" and not (folder / "stickers.txt").is_symlink()
    assert [each.name for each in folder.iterdir()] == ["stickers.txt"]
