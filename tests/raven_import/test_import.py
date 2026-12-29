"""One export goes in, and the app that starts on the result knows the people."""

from collections.abc import Iterator

import pytest

from tests.raven.harness import MIRA, OWEN, Harness
from tests.raven_import.fake_export import Move

CAT = "- Has a cat (the person wrote it, 20 Dec 2026, 100)\n"
CHESS = "- Plays chess (the person wrote it, 21 Dec 2026, 103)\n"


@pytest.fixture
def raven(move: Move) -> Iterator[Harness]:
    """The new Raven, right after its first start on what the import left."""
    move.claude_learns(CAT, CHESS)
    move.fill()
    assert "REFUSED" not in move.run("finish", which="yes")
    harness = move.start(AGENT="on")
    yield harness
    harness.agent.stop()


def test_the_conversation_knows_each_person_from_the_first_word(raven: Harness) -> None:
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

    history = {path.name: path.read_text() for path in (raven.data / "history").iterdir()}
    assert history.keys() == {"index.json", f"{MIRA}.jsonl", f"{OWEN}.jsonl"}
    assert "PRIVATE-A" in history[f"{MIRA}.jsonl"] and "PRIVATE-E" in history[f"{OWEN}.jsonl"]

    # And nothing is learned twice from them.
    raven.go("2026-12-26 20:01")
    raven.wait(60)
    assert raven.agent.sdk.sides == []
