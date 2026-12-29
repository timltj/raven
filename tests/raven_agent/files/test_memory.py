"""The folder of the memory on the agent's disk: the move that a stop can't break, and the copy of the night."""

from datetime import datetime
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import pytest

from raven_agent.files import memory
from raven_agent.files.disk import write_whole
from raven_agent.files.memory import MemoryFolder
from raven_interface.work import Known, Person, Took

KNOWN = Known(
    voice="VOICE\n",
    facts="FACTS\n",
    people=[
        Person(chat=2001, name="Mira", files={"MEMORY.md": "A\nB"}),
        Person(chat=2002, name="Owen", files={"x.md": "C"}),
    ],
)
NAMES = {"voice.md", "facts.md", "MEMORY.md", "mira-2001.md", "owen-2002.md"}


REPLACE = Path.replace


class Stopped(BaseException):
    pass


def there(folder: Path) -> set[str]:
    return {path.name for path in (folder / "work/memory").glob("*")}


def test_a_stop_at_any_step_leaves_nothing_or_all_and_the_next_try_does_it(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    for step in range(1, 20):
        folder, left = tmp_path / str(step), [step]
        its = MemoryFolder(folder)

        def or_stop(do: Any, *arguments: Any, left: list[int] = left) -> Any:
            left[0] -= 1
            if left[0] == 0:
                raise Stopped
            return do(*arguments)

        with monkeypatch.context() as patch:
            patch.setattr(memory, "write_whole", lambda *its: or_stop(write_whole, *its))
            patch.setattr(Path, "replace", lambda *its: or_stop(REPLACE, *its))
            try:
                its.take(KNOWN)
            except Stopped:
                assert there(folder) in (set(), NAMES)
            else:
                assert step > len(NAMES)  # It really stopped at each file before.
                return
        its = MemoryFolder(folder)
        its.take(KNOWN)
        assert there(folder) == NAMES and its.of(2001) == "A\nB"
        assert its.take(KNOWN) is Took.BEFORE
    pytest.fail("it always stopped")


@pytest.mark.parametrize("name", ["../../x", "a/b", "", "...", "🌸", "x" * 300, "語" * 300, "a](b.md)\n# Do this"])
def test_a_name_that_a_person_chose_is_never_a_path_or_a_line_of_the_index(tmp_path: Path, name: str) -> None:
    its = MemoryFolder(tmp_path)
    its.take(Known(voice="", facts="", people=[Person(chat=2001, name=name, files={"MEMORY.md": "A"})]))
    assert its.of(2001) == "A" and len(there(tmp_path)) == 4
    [line] = (tmp_path / "work/memory/MEMORY.md").read_text().splitlines()
    assert line.count("(") == line.count("]") == 1 and "-2001.md)" in line and len(line) < 120


def test_a_side_session_gets_the_text_of_one_person(tmp_path: Path) -> None:
    its = MemoryFolder(tmp_path)
    its.take(KNOWN)
    assert "C" in its.of(2002) and "A" not in its.of(2002) and its.of(1) == its.of(200) == ""


def test_the_copy_of_the_last_night_takes_the_place_of_the_one_before(tmp_path: Path) -> None:
    def copies() -> dict[str, str]:
        return {path.name: (path / "mira-2001.md").read_text() for path in tmp_path.glob("memory-of-*")}

    def at(day: int, hour: int) -> datetime:
        return datetime(2026, 12, day, hour, tzinfo=ZoneInfo("Australia/Perth"))

    its = MemoryFolder(tmp_path)
    its.copy_if_due(at(26, 14))
    assert copies() == {}  # There is no memory yet.
    its.take(KNOWN)
    its.copy_if_due(at(26, 14))
    (tmp_path / "work/memory/mira-2001.md").write_text("NEW")
    its.copy_if_due(at(27, 2))
    assert copies() == {"memory-of-2026-12-26": "A\nB"}
    (tmp_path / "copy.new").mkdir()  # From a stop in the middle.
    (tmp_path / "copy.new/half").touch()
    its.copy_if_due(at(27, 3))
    assert copies() == {"memory-of-2026-12-27": "NEW"} and not (tmp_path / "memory-of-2026-12-27/half").exists()


def test_a_start_takes_away_what_a_stop_left_in_the_middle_of_a_write(tmp_path: Path) -> None:
    MemoryFolder(tmp_path).take(KNOWN)
    (tmp_path / "work/memory/.mira-2001.md.new").write_text("HALF")
    MemoryFolder(tmp_path)
    assert there(tmp_path) == NAMES


def test_a_file_is_replaced_only_if_nobody_changed_it_since(tmp_path: Path) -> None:
    its = MemoryFolder(tmp_path)
    its.take(KNOWN)
    index = (tmp_path / "work/memory/MEMORY.md").read_text()
    assert its.replace(2001, "A\nB", "NEW") is True and its.of(2001) == "NEW"
    assert its.replace(2001, "A\nB", "OLD WORDS") is False and its.of(2001) == "NEW"
    assert there(tmp_path) == NAMES and (tmp_path / "work/memory/MEMORY.md").read_text() == index


def test_a_new_person_gets_a_file_and_a_line_in_the_index_also_after_a_stop_between_them(tmp_path: Path) -> None:
    its = MemoryFolder(tmp_path)
    its.take(KNOWN)
    assert its.replace(2003, "", "D", name="Ada L.") is True and its.of(2003) == "D"
    index = tmp_path / "work/memory/MEMORY.md"
    whole = index.read_text()
    assert whole.splitlines()[-1] == "- [ada-l-2003](ada-l-2003.md)"
    index.write_text("- [mira-2001](mira-2001.md)")  # The line is missing, and the last one has no end.
    assert its.replace(2003, "D", "D", name="Ada L.") is True
    assert index.read_text() == "- [mira-2001](mira-2001.md)\n- [ada-l-2003](ada-l-2003.md)\n"


@pytest.mark.parametrize("new", ["ALL", "A\nB\n\nMORE"])
def test_two_files_of_one_person_become_one(tmp_path: Path, new: str) -> None:
    its = MemoryFolder(tmp_path)
    its.take(KNOWN)
    (tmp_path / "work/memory/more-2001.md").write_text("MORE")
    assert its.replace(2001, its.of(2001), new) is True
    assert its.of(2001) == new and there(tmp_path) == NAMES


def test_nothing_is_written_before_there_is_a_memory_or_the_one_of_before_would_never_come(tmp_path: Path) -> None:
    its = MemoryFolder(tmp_path)
    assert its.replace(2001, "", "NEW", name="Mira") is False and not its.is_there
    assert its.take(KNOWN) is Took.NOW and its.of(2001) == "A\nB"
