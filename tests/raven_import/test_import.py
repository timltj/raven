"""One export goes in, and the app that starts on the result knows the people."""

from collections.abc import Iterator

import pytest

from tests.raven.world import MIRA, OWEN, World
from tests.raven_import.made_up import Move

CAT = "- Has a cat (the person wrote it, 20 Dec 2026, 100)\n"
CHESS = "- Plays chess (the person wrote it, 21 Dec 2026, 103)\n"


def test_the_app_starts_with_the_chats_of_the_export(move: Move) -> None:
    """The import needs nothing else than the export and its password."""
    move.fill()
    assert move.given(MIRA) == [("person", "hey PRIVATE-A"), ("owner", "yo PRIVATE-B"), ("person", "u free? PRIVATE-C")]


@pytest.fixture
def raven(move: Move) -> Iterator[World]:
    """The new Raven, right after its first start on what the import left."""
    move.claude_learns(CAT, CHESS)
    move.fill()
    assert "REFUSED" not in move.run("finish", which="yes")
    world = move.start(AGENT="on")
    yield world
    world.agent.stop()


def test_the_conversation_knows_each_person_from_the_first_word(raven: World) -> None:
    raven.types("who has a cat?")
    assert "answer 1" in raven.told
    paths = [path for _, path in raven.agent.calls]
    assert paths.index("/memory") < paths.index("/work")
    memory = raven.agent.folder / "work/memory"
    assert {path.name: path.read_text() for path in memory.iterdir()} == {
        "mira-2001.md": CAT,
        "owen-2002.md": CHESS,
        "voice.md": "VOICE-RULES\n",
        "facts.md": "<!-- NOTE-FOR-OWNER -->\nME-FACT\n",
        "MEMORY.md": "- [mira-2001](mira-2001.md)\n- [owen-2002](owen-2002.md)\n",
    }


def test_the_agent_can_read_what_was_written_before(raven: World) -> None:
    history = {path.name: path.read_text() for path in (raven.data / "history").iterdir()}
    assert history.keys() == {"index.json", f"{MIRA}.jsonl", f"{OWEN}.jsonl"}
    assert "PRIVATE-A" in history[f"{MIRA}.jsonl"] and "PRIVATE-E" in history[f"{OWEN}.jsonl"]


def test_nothing_is_learned_twice_from_the_messages_of_the_import(raven: World) -> None:
    raven.go("2026-12-26 20:01")
    raven.wait(60)
    assert raven.agent.sdk.sides == []
