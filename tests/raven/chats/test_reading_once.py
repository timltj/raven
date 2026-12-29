"""A chat's files are read again only when they are other ones, and then in the same step."""

import gc
import sys
from collections.abc import Callable
from pathlib import Path
from shutil import rmtree
from typing import Any

import pytest

from raven.chats.state import Message
from tests.raven.harness import MIRA, OWEN, Harness

opened: list[str] = []


@pytest.fixture(scope="module", autouse=True)
def note_what_is_opened() -> None:
    """Python has no way to take such a hook away again."""

    def hook(event: str, args: tuple[Any, ...]) -> None:
        if event == "open":
            opened.append(str(args[0]))

    sys.addaudithook(hook)


def opened_in_a_step(harness: Harness) -> list[str]:
    """The files of the chats that one step opens."""
    opened.clear()
    harness.bot.step()
    return [path for path in opened if path.startswith(f"{harness.data / 'chats'}/")]


def test_a_step_without_news_opens_no_file_of_a_chat(harness: Harness) -> None:
    harness.draft("yo")
    harness.owner_writes(OWEN, "hey")
    assert opened_in_a_step(harness)
    harness.settle()
    assert opened_in_a_step(harness) == []


def change(folder: Path) -> None:
    """To words of the same length, in the same file."""
    path = folder / "history.jsonl"
    path.write_text(path.read_text().replace("BEFORE", "BEHIND"))


def damage_history(folder: Path) -> None:
    (folder / "history.jsonl").write_text('{"text": ')


def damage_state(folder: Path) -> None:
    (folder / "state.json").write_text('{"name": ')


@pytest.mark.parametrize(
    ("happens", "there", "gone"),
    [
        (change, "BEHIND", "BEFORE"),
        (damage_history, "Mira", "BEFORE"),
        (damage_state, "Someone", "Mira"),
        (rmtree, "[]", "Mira"),
    ],
)
def test_what_happens_to_a_file_counts_in_the_next_step(
    harness: Harness, happens: Callable[[Path], None], there: str, gone: str
) -> None:
    """`data/history/` shows what the step has seen."""
    harness.owner_writes(MIRA, "BEFORE")
    harness.settle()
    assert opened_in_a_step(harness) == []
    happens(harness.data / f"chats/{MIRA}")
    harness.bot.step()
    seen = "".join(path.read_text() for path in (harness.data / "history").iterdir())
    assert there in seen and gone not in seen


def test_the_words_of_a_deleted_chat_leave_the_memory_of_the_program(harness: Harness) -> None:
    def kept() -> list[Message]:
        gc.collect()
        return [each for each in gc.get_objects() if isinstance(each, Message) and each.text == "HUSH"]

    body = harness.owner_writes(MIRA, "HUSH")
    harness.settle()
    assert kept()
    harness.deletes(body)
    harness.settle()
    assert kept() == []
