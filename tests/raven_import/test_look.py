"""The owner reads what Claude remembers before the app runs. Only this step shows names and words, and only in a
Terminal."""

import io
from collections.abc import Callable

import pytest

from raven_import.cli import main
from tests.raven_import.fake_export import Move

Look = Callable[..., str]


class Terminal(io.StringIO):
    def isatty(self) -> bool:
        return True


@pytest.fixture
def look(move: Move, monkeypatch: pytest.MonkeyPatch) -> Look:
    """What the owner sees if they type these lines."""
    move.claude_learns("- Has a cat (100)", "- Likes \x1b[2Jchess (104)")
    move.save()
    for step in ("list", "fill", "two"):
        move.run(step)
        if step == "list":
            move.owner_checks()

    def types(*lines: str, output: type[io.StringIO] = Terminal) -> str:
        screen = output()
        with monkeypatch.context() as patch:
            patch.setattr("sys.stdin", Terminal("".join(f"{line}\n" for line in lines)))
            patch.setattr("sys.stdout", screen)
            try:
                main(["look", "--data", str(move.data)])
            except SystemExit as stopped:
                return f"REFUSED {stopped.code}"
        return screen.getvalue()

    return types


def test_they_pick_people_and_reads_their_memories(move: Move, look: Look) -> None:
    before = move.stored()
    seen = look("1", "2", "")
    assert "1  Mira" in seen and "2  Owen" in seen  # The one with the most messages first.
    assert seen.index("Has a cat") < seen.index("chess")
    assert "\x1b" not in seen  # A person can write what a Terminal takes as a command.
    assert move.stored() == before


def test_it_works_only_in_a_terminal(move: Move, look: Look) -> None:
    """Else the words could get into a log, or to Claude."""
    assert "only in a Terminal" in look("1", "", output=io.StringIO)
    assert "only in a Terminal" in move.command("look", "--data", str(move.data), typed="1\n")
