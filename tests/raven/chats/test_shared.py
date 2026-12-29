"""The voice and the facts come from `me/` once. `memory/test_memory.py` has how the agent gets them."""

from pathlib import Path

import pytest

from raven.chats.shared import NoTexts
from tests.raven.world import World

EXAMPLE = Path(__file__).parents[3] / "example"


@pytest.mark.parametrize("name", ["voice.md", "facts.md"])
@pytest.mark.parametrize("how", ["whole", "without its note"])
def test_the_example_that_nobody_changed_is_refused(world: World, name: str, how: str) -> None:
    """Else Claude takes what is made up for the owner's own, and the files are copied only once."""
    world.data = world.data.with_name("other")
    mine = (world.me / name).read_text()
    example = (EXAMPLE / name).read_text()
    (world.me / name).write_text(example if how == "whole" else example.partition("-->")[2])
    with pytest.raises(NoTexts) as error:
        world.start()
    [other] = {"voice.md", "facts.md"} - {name}
    assert f"me/{name} is still the example" in str(error.value) and f"me/{other}" not in str(error.value)
    (world.me / name).write_text(mine)
    world.start()


def test_a_changed_example_is_enough_to_start(world: World) -> None:
    world.data = world.data.with_name("other")
    for name, old, new in (("voice.md", "no rush", "no hurry"), ("facts.md", "Pickle", "Gherkin")):
        (world.me / name).write_text((EXAMPLE / name).read_text().replace(old, new))
    world.start()
    world.ready()
    memory = world.agent.folder / "work/memory"
    assert "Gherkin" in (memory / "facts.md").read_text() and "no hurry" in (memory / "voice.md").read_text()


def test_a_later_change_on_the_mac_does_nothing(world: World) -> None:
    (world.me / "facts.md").write_text("ANOTHER-FACT")
    world.start()
    world.settle()
    assert "ME-FACT" in (world.agent.folder / "work/memory/facts.md").read_text()
    assert "ANOTHER-FACT" not in world.stored() and len(world.events("voice_copied")) == 1


@pytest.mark.parametrize("fault", ["missing", "empty"])
def test_the_first_start_needs_both_files(world: World, fault: str) -> None:
    world.data = world.data.with_name("other")
    facts = world.me / "facts.md"
    facts.write_text("<!-- only a note -->")
    if fault == "missing":
        facts.unlink()
    with pytest.raises(NoTexts, match=r"me/facts\.md"):
        world.start()
    facts.write_text("A-FACT")
    world.start()  # Nothing half was left.
    assert (world.data / "shared/facts.md").read_text() == "A-FACT"
