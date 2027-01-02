"""The one way to ask the agent, for each feature that uses it: if the agent is away, and also on a full disk, the work is done,
and Claude is paid once for it. `test_stops.py` has the stops of both.
"""

import json
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pytest

from raven.core.storage import write_whole
from tests.raven.crash import patch_writes
from tests.raven.harness import MIRA, Harness
from tests.raven.stickers.test_descriptions import gives, pack

Json = dict[str, Any]
CELLO = "- Plays the cello (the person wrote it, 26 Dec 2026)\n"
MINUTE = 60


def memory(harness: Harness) -> Path:
    return harness.agent.folder / f"work/memory/mira-{MIRA}.md"


def knows_only_the_cello(harness: Harness) -> bool:
    return memory(harness).exists() and memory(harness).read_text() == CELLO


# --- the features: what makes the work due, and what is there once it is done ---


def she_writes(harness: Harness) -> None:
    harness.writes(MIRA, "hi")
    harness.settle()
    harness.wait(5)


def the_evening_comes(harness: Harness) -> None:
    harness.owner_writes(MIRA, "I heard that you play the cello")
    harness.settle()
    harness.agent.sdk.learns_with = lambda side: {"memory": CELLO, "gone": []}
    harness.go("2026-12-26 20:00")


def she_deletes_a_message(harness: Harness) -> None:
    body = harness.owner_writes(MIRA, "HUSH")
    harness.owner_writes(MIRA, "hey")
    harness.settle()
    memory(harness).write_text(f"- HUSH (the person wrote it, 26 Dec 2026, {body['message_id']})\n{CELLO}")
    harness.agent.sdk.looks_with = lambda side: {"text": CELLO}
    harness.deletes(body)
    harness.settle()
    harness.wait(5)


def the_owner_gives_a_pack(harness: Harness) -> None:
    pack(harness, "cat")
    gives(harness)


@dataclass(frozen=True)
class Feature:
    begins: Callable[[Harness], object]
    is_done: Callable[[Harness], bool]
    file: str = ""  # What it stores. The look at stickers stores only its tries.


FEATURES = {
    "a draft": Feature(she_writes, lambda harness: len({*harness.cards()}) == 1, "drafts"),
    "learning": Feature(
        the_evening_comes,
        lambda harness: knows_only_the_cello(harness) and len(harness.events("agent_learned")) == 1,
        "learning",
    ),
    "a correction": Feature(
        she_deletes_a_message,
        lambda harness: knows_only_the_cello(harness) and "HUSH" not in harness.stored(),
        "corrections",
    ),
    "stickers": Feature(the_owner_gives_a_pack, lambda harness: "A picture of cat" in harness.stored()),
}


@pytest.fixture(params=FEATURES)
def feature(request: pytest.FixtureRequest) -> Feature:
    return FEATURES[request.param]


@pytest.fixture(params=[name for name, its in FEATURES.items() if its.file])
def stores(request: pytest.FixtureRequest) -> Feature:
    """Those that store the work itself."""
    return FEATURES[request.param]


def paid(harness: Harness) -> int:
    return len(harness.agent.sdk.sides)


def goes_on(harness: Harness) -> None:
    for _ in range(8):
        harness.wait(MINUTE)


def nothing_is_left(harness: Harness) -> bool:
    """The agent forgot the work, with all words in it."""
    return not [*(harness.agent.folder / "jobs").iterdir()]


# --- an agent that is away ---


def test_an_agent_that_is_away_gets_the_work_when_it_is_back(harness: Harness, feature: Feature) -> None:
    harness.agent.stop()
    feature.begins(harness)
    goes_on(harness)
    harness.agent.start()
    goes_on(harness)
    assert feature.is_done(harness) and paid(harness) == 1 and nothing_is_left(harness)
    assert not harness.events("run_failed")


# --- a full disk at the end of a run ---


def one_write_fails(harness: Harness, patch: pytest.MonkeyPatch, nth: int) -> list[int]:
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
        harness = Harness(tmp_path / str(nth)).ready()
        harness.agent.hold_sides()
        feature.begins(harness)
        with monkeypatch.context() as patch:
            failed = one_write_fails(harness, patch, nth)
            harness.sides_go_on()
            goes_on(harness)
        assert feature.is_done(harness) and paid(harness) == 1 and nothing_is_left(harness), nth
        harness.agent.stop()
        if not failed:
            assert nth > 3  # What follows, the note that it is over, and the file of the feature.
            return
    pytest.fail("the disk was always full")


# --- a bug ---


def breaks(*_: object) -> Any:
    raise ValueError("made up")


@pytest.mark.parametrize("place", ["in the thread of the run", "at its end"])
def test_a_bug_is_one_line_in_the_log_with_the_id_of_the_run(
    harness: Harness, monkeypatch: pytest.MonkeyPatch, place: str
) -> None:
    harness.expects_bugs = True
    parts = harness.bot.parts
    with monkeypatch.context() as patch:
        if place == "at its end":
            patch.setattr(parts.replies, "finish", breaks)
        else:
            patch.setattr(parts.conversation._client, "do", breaks)
        she_writes(harness)
    [bug], [began] = harness.events("work_failed"), harness.events("run_started")
    assert "error=ValueError" in bug and began.split("run=")[1].split()[0] == bug.split("run=")[1].split()[0]
    goes_on(harness)
    assert harness.cards() and nothing_is_left(harness)


# --- what an older version has stored. These are its files, letter for letter ---

ID = "0123456789abcdef0123456789abcdef"


def as_before(harness: Harness, feature: Feature) -> Json:
    """The file of this feature as the version before wrote it, for the work that is under way."""
    newest = harness.telegram._id
    as_of = harness.bot.parts.trace_log._forgotten.number
    if feature.file == "drafts":
        work = {"kind": "card_for", "id": ID, "chat": MIRA, "name": "Mira", "files": [], "maybe_sent": []}
        going = {"work": {**work, "emojis": {}, "stickers": ""}, "version": "", "as_of": as_of}
        going["version"] = harness.bot.parts.cards._chats.version(MIRA)
        return {"going": {str(MIRA): going}}
    if feature.file == "learning":
        learn = {"kind": "learn", "id": ID, "chat": MIRA, "name": "Mira", "since": 0, "until": newest}
        return {"began": int(harness.now), "asked": [{"work": learn, "as_of": as_of}], "try_at": 0, "changed": {}}
    deleted = newest - 1
    correct = {"kind": "correct", "id": ID, "chat": MIRA, "edited": [], "deleted": [deleted]}
    done = [{"id": deleted, "at": int(harness.now) - 5, "is_deleted": True}]
    todo = {"work": {**correct, "is_gone": False, "by_program": False}, "done": done, "during": [], "after": []}
    return {"to_do": [{**todo, "at": 0, "failures": 0}]}


def test_work_of_the_version_before_goes_on_after_the_update(
    harness: Harness, monkeypatch: pytest.MonkeyPatch, stores: Feature
) -> None:
    module = {"drafts": "raven.cards.draft_requests", "learning": "raven.memory.learning"}
    monkeypatch.setattr(f"{module.get(stores.file, 'raven.memory.corrections')}.new_id", lambda: ID)
    harness.agent.hold_sides()
    stores.begins(harness)
    path = harness.data / f"agent/{stores.file}.json"
    now = json.loads(path.read_text())
    if stores.file == "drafts":  # These two are gone since January 2027.
        now["going"][str(MIRA)]["work"] |= {"emojis": {}, "stickers": ""}
    assert now == as_before(harness, stores)
    path.write_text(json.dumps(as_before(harness, stores)))
    harness.start()
    harness.settle()
    harness.sides_go_on()
    goes_on(harness)
    assert stores.is_done(harness) and paid(harness) == 1 and nothing_is_left(harness)
