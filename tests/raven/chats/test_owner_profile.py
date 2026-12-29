"""The voice and the facts come from `me/` once. `memory/test_memory.py` has how the agent gets them."""

from pathlib import Path

import pytest

from raven.chats.owner_profile import NoTextsError
from tests.raven.harness import Harness

EXAMPLE = Path(__file__).parents[3] / "examples"


@pytest.mark.parametrize(("name", "how"), [("voice.md", "whole"), ("facts.md", "without its note")])
def test_the_example_that_nobody_changed_is_refused(harness: Harness, name: str, how: str) -> None:
    """Else Claude takes what is made up for the owner's own, and the files are copied only once."""
    harness.data = harness.data.with_name("other")
    mine = (harness.me / name).read_text()
    example = (EXAMPLE / name).read_text()
    (harness.me / name).write_text(example if how == "whole" else example.partition("-->")[2])
    with pytest.raises(NoTextsError) as error:
        harness.start()
    [other] = {"voice.md", "facts.md"} - {name}
    assert f"me/{name} is still the example" in str(error.value) and f"me/{other}" not in str(error.value)
    (harness.me / name).write_text(mine)
    harness.start()


def test_a_changed_example_is_enough_to_start(harness: Harness) -> None:
    harness.data = harness.data.with_name("other")
    for name, old, new in (("voice.md", "no rush", "no hurry"), ("facts.md", "Pickle", "Gherkin")):
        (harness.me / name).write_text((EXAMPLE / name).read_text().replace(old, new))
    harness.start()
    harness.ready()
    memory = harness.agent.folder / "work/memory"
    assert "Gherkin" in (memory / "facts.md").read_text() and "no hurry" in (memory / "voice.md").read_text()


def test_a_later_change_on_the_mac_does_nothing(harness: Harness) -> None:
    (harness.me / "facts.md").write_text("ANOTHER-FACT")
    harness.start()
    harness.settle()
    assert "ME-FACT" in (harness.agent.folder / "work/memory/facts.md").read_text()
    assert "ANOTHER-FACT" not in harness.stored() and len(harness.events("voice_copied")) == 1


def test_the_first_start_needs_both_files(harness: Harness) -> None:
    harness.data = harness.data.with_name("other")
    facts = harness.me / "facts.md"
    facts.write_text("<!-- only a note -->")
    with pytest.raises(NoTextsError, match=r"me/facts\.md"):
        harness.start()
    facts.write_text("A-FACT")
    harness.start()  # Nothing half was left.
    assert (harness.data / "shared/facts.md").read_text() == "A-FACT"
