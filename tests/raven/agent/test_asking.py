"""The one way to ask the agent, for each feature that uses it: if the agent is away, and also on a full disk, the work is done,
and Claude is paid once for it. `test_stops.py` has the stops of both.
"""

import json
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pytest

from raven.core.files import write_whole
from tests.raven.stickers.test_looks import gives, pack
from tests.raven.stop import patch_writes
from tests.raven.world import MIRA, World

Json = dict[str, Any]
CELLO = "- Plays the cello (the person wrote it, 26 Dec 2026)\n"
MINUTE = 60


def memory(world: World) -> Path:
    return world.agent.folder / f"work/memory/mira-{MIRA}.md"


def knows_only_the_cello(world: World) -> bool:
    return memory(world).exists() and memory(world).read_text() == CELLO


# --- the features: what makes the work due, and what is there once it is done ---


def she_writes(world: World) -> None:
    world.writes(MIRA, "hi")
    world.settle()
    world.wait(5)


def the_evening_comes(world: World) -> None:
    world.owner_writes(MIRA, "I heard that you play the cello")
    world.settle()
    world.agent.sdk.learns_with = lambda side: {"memory": CELLO, "gone": []}
    world.go("2026-12-26 20:00")


def she_deletes_a_message(world: World) -> None:
    body = world.owner_writes(MIRA, "HUSH")
    world.owner_writes(MIRA, "hey")
    world.settle()
    memory(world).write_text(f"- HUSH (the person wrote it, 26 Dec 2026, {body['message_id']})\n{CELLO}")
    world.agent.sdk.looks_with = lambda side: {"text": CELLO}
    world.deletes(body)
    world.settle()
    world.wait(5)


def the_owner_gives_a_pack(world: World) -> None:
    pack(world, "cat")
    gives(world)


@dataclass(frozen=True)
class Feature:
    begins: Callable[[World], object]
    is_done: Callable[[World], bool]
    file: str = ""  # What it stores. The look at stickers stores only its tries.


FEATURES = {
    "a draft": Feature(she_writes, lambda world: len({*world.cards()}) == 1, "drafts"),
    "learning": Feature(
        the_evening_comes,
        lambda world: knows_only_the_cello(world) and len(world.events("agent_learned")) == 1,
        "learning",
    ),
    "a correction": Feature(
        she_deletes_a_message,
        lambda world: knows_only_the_cello(world) and "HUSH" not in world.stored(),
        "corrections",
    ),
    "stickers": Feature(the_owner_gives_a_pack, lambda world: "A picture of cat" in world.stored()),
}


@pytest.fixture(params=FEATURES)
def feature(request: pytest.FixtureRequest) -> Feature:
    return FEATURES[request.param]


@pytest.fixture(params=[name for name, its in FEATURES.items() if its.file])
def stores(request: pytest.FixtureRequest) -> Feature:
    """Those that store the work itself."""
    return FEATURES[request.param]


def paid(world: World) -> int:
    return len(world.agent.sdk.sides)


def goes_on(world: World) -> None:
    for _ in range(8):
        world.wait(MINUTE)


def nothing_is_left(world: World) -> bool:
    """The agent forgot the work, with all words in it."""
    return not [*(world.agent.folder / "jobs").iterdir()]


# --- an agent that is away ---


def test_an_agent_that_is_away_gets_the_work_when_it_is_back(world: World, feature: Feature) -> None:
    world.agent.stop()
    feature.begins(world)
    goes_on(world)
    world.agent.start()
    goes_on(world)
    assert feature.is_done(world) and paid(world) == 1 and nothing_is_left(world)
    assert not world.events("run_failed")


# --- a full disk at the end of a run ---


def one_write_fails(world: World, patch: pytest.MonkeyPatch, nth: int) -> list[int]:
    """The disk of the bot is full for this write, from now on. The list is empty until then."""
    left, failed = [nth], list[int]()

    def write(path: Path, content: str | bytes) -> None:
        left[0] -= 1
        if left[0] == 0:
            failed.append(nth)
            raise OSError("made up")
        write_whole(path, content)

    patch_writes(patch, write)
    return failed


def test_on_a_full_disk_the_end_waits_and_nothing_is_paid_twice(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    feature = FEATURES["a draft"]
    for nth in range(1, 40):
        world = World(tmp_path / str(nth)).ready()
        world.agent.hold_sides()
        feature.begins(world)
        with monkeypatch.context() as patch:
            failed = one_write_fails(world, patch, nth)
            world.sides_go_on()
            goes_on(world)
        assert feature.is_done(world) and paid(world) == 1 and nothing_is_left(world), nth
        world.agent.stop()
        if not failed:
            assert nth > 3  # What follows, the note that it is over, and the file of the feature.
            return
    pytest.fail("the disk was always full")


# --- a bug ---


def breaks(*_: object) -> Any:
    raise ValueError("made up")


@pytest.mark.parametrize("place", ["in the thread of the run", "at its end"])
def test_a_bug_is_one_line_in_the_log_with_the_id_of_the_run(
    world: World, monkeypatch: pytest.MonkeyPatch, place: str
) -> None:
    world.expects_bugs = True
    parts = world.bot.parts
    with monkeypatch.context() as patch:
        if place == "at its end":
            patch.setattr(parts.replies, "finish", breaks)
        else:
            patch.setattr(parts.conversation._client, "do", breaks)
        she_writes(world)
    [bug], [began] = world.events("work_failed"), world.events("run_started")
    assert "error=ValueError" in bug and began.split("run=")[1].split()[0] == bug.split("run=")[1].split()[0]
    goes_on(world)
    assert world.cards() and nothing_is_left(world)


# --- what an older version has stored. These are its files, letter for letter ---

ID = "0123456789abcdef0123456789abcdef"


def as_before(world: World, feature: Feature) -> Json:
    """The file of this feature as the version before wrote it, for the work that is under way."""
    newest = world.telegram._id
    as_of = world.bot.parts.trace_log._forgotten.number
    if feature.file == "drafts":
        work = {"kind": "card_for", "id": ID, "chat": MIRA, "name": "Mira", "files": [], "maybe_sent": []}
        going = {"work": {**work, "emojis": {}, "stickers": ""}, "version": "", "as_of": as_of}
        going["version"] = world.bot.parts.cards._chats.version(MIRA)
        return {"going": {str(MIRA): going}}
    if feature.file == "learning":
        learn = {"kind": "learn", "id": ID, "chat": MIRA, "name": "Mira", "since": 0, "until": newest}
        return {"began": int(world.now), "asked": [{"work": learn, "as_of": as_of}], "try_at": 0, "changed": {}}
    deleted = newest - 1
    correct = {"kind": "correct", "id": ID, "chat": MIRA, "edited": [], "deleted": [deleted]}
    done = [{"id": deleted, "at": int(world.now) - 5, "is_deleted": True}]
    todo = {"work": {**correct, "is_gone": False, "by_program": False}, "done": done, "during": [], "after": []}
    return {"to_do": [{**todo, "at": 0, "failures": 0}]}


def test_work_of_the_version_before_goes_on_after_the_update(
    world: World, monkeypatch: pytest.MonkeyPatch, stores: Feature
) -> None:
    module = {"drafts": "raven.cards.at_agent", "learning": "raven.memory.learning"}
    monkeypatch.setattr(f"{module.get(stores.file, 'raven.memory.corrections')}.new_id", lambda: ID)
    world.agent.hold_sides()
    stores.begins(world)
    path = world.data / f"agent/{stores.file}.json"
    assert json.loads(path.read_text()) == as_before(world, stores)
    path.write_text(json.dumps(as_before(world, stores)))
    world.start()
    world.settle()
    world.sides_go_on()
    goes_on(world)
    assert stores.is_done(world) and paid(world) == 1 and nothing_is_left(world)
