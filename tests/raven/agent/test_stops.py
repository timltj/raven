"""The bot or the agent stops at any moment, and afterwards everything is done once: what went to Telegram, what Claude was
asked, and what is on the disk is the same as without a stop.

Each case is played once without a stop. Then it is played again and again, and each time the stop comes one moment later:
around each write, each call to Telegram, and before each piece that the agent sends.
"""

import json
from collections import Counter
from collections.abc import Callable
from contextlib import suppress
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import pytest

from raven.conversation.questions import OVER
from raven.core.files import write_whole
from raven.stickers.looks import ID
from raven_interface.files import STICKERS
from tests.raven.cards import card
from tests.raven.fake_sdk import Side, asks, drafts
from tests.raven.made_up_files import PNG
from tests.raven.memory.test_memory import BEFORE, FACTS, VOICE
from tests.raven.stickers.test_looks import gives, pack
from tests.raven.stop import AgentStop, Stop
from tests.raven.world import MIRA, OWEN, Stopped, World

MINUTE = 60
UNCLEAR = "I can't tell if this arrived"
CELLO = "- Plays the cello (the person wrote it, 26 Dec 2026)\n"
Do = Callable[[World], object]


@dataclass(frozen=True)
class Case:
    """The owner and the people do one step after the other, also after a stop."""

    steps: list[Do]
    before: Do = lambda world: None  # What was there when nothing could stop yet.
    talks: Callable[[World, str], Any] = lambda world, prompt: None  # What the conversation does with a prompt.
    learns: Callable[[Side], Any] = lambda side: None
    looks: Callable[[Side], Any] = lambda side: None
    gone: str = ""  # What may be on no disk afterwards.
    # What the owner does again if they see that nothing came of it, because a stop can lose a tap, or a sticker.
    again: list[Do] = field(default_factory=list)
    # See `stickers/looks.py`: a sticker has two tries, and a stop during one can cost it. What is left of a look, which has
    # nothing of a chat, stays until the next one.
    is_a_look: bool = False
    may_miss: str = ""  # What the owner may not be told after a stop of the agent.
    at_least: int = 8  # Moments. With fewer, the test looks at nothing.


@dataclass
class Seen:
    """All that must be the same, with and without a stop. See `wrong_in`."""

    got: dict[int, list[str]]
    told: Counter[str]
    prompts: list[str]
    sides: int
    sessions: list[list[str]]
    memory: dict[str, str]
    files: list[str] = field(default_factory=list)


# --- the cases ---


def taps(label: str) -> Do:
    """On each message that has this button. After a stop, a second one can have it, and that one may do nothing."""

    def tap(world: World) -> None:
        for number, message in [*world.telegram.bot_chat.items()]:
            for button in (each for row in message["markup"].get("inline_keyboard", []) for each in row):
                if button["text"] == label:
                    world.press(number, button["callback_data"])
        world.settle()

    return tap


def mira_wrote(world: World) -> None:
    world.writes(MIRA, "see you at 7?")
    world.owner_writes(MIRA, "yes")
    world.settle()


def mira_wrote_and_answers_take_long(world: World) -> None:
    mira_wrote(world)
    world.agent.hold()


def sends_a_photo(world: World) -> None:
    world.telegram.wrote_at[MIRA] = world.now
    world.sends_file(MIRA, PNG, caption="look")


def late(world: World, prompt: str) -> Any:
    """If the answer begins again after the card was sent, Claude reads in the chat that she has it."""
    if "late" not in prompt:
        return "She has it."
    has_it = "running late" in (world.data / f"history/{MIRA}.jsonl").read_text()
    return "Here it is." if has_it else [card(world, MIRA, "running late, sorry"), "Here it is."]


def knows_before(world: World) -> None:
    write_whole(world.data / "shared/voice.md", VOICE)
    write_whole(world.data / "shared/facts.md", FACTS)
    for person, files in BEFORE.items():
        world.writes(person, "hi")
        world.owner_writes(person, "hey")
        world.settle()
        for name, text in files.items():
            write_whole(world.data / f"chats/{person}/memory" / name, text)
    world.new_agent()


def a_secret_is_in_the_memory(world: World) -> None:
    """She wrote about her cat, and the memory and the conversation have it from there."""
    number = world.writes(MIRA, "my cat is HUSH")["message_id"]
    world.settle()
    entry = f"- Her cat is HUSH (the person wrote it, 26 Dec 2026, {number})\n"
    write_whole(world.agent.folder / f"work/memory/mira-{MIRA}.md", entry + CELLO)
    write_whole(world.agent.folder / "work/memory/MEMORY.md", f"- [Mira](mira-{MIRA}.md)\n")


def she_deletes_it(world: World) -> None:
    world.deletes({**world.message(MIRA, MIRA), "message_id": world.telegram.newest[MIRA]})


def starts(world: World) -> None:
    with suppress(Stopped):
        world.start()
        world.settle()


CASES = {
    "an answer": Case(
        steps=[lambda world: world.types("can ben come?"), lambda world: world.types("and the other one?")],
        talks=lambda world, prompt: "No." if "ben" in prompt else "Yes.",
    ),
    "words during an answer": Case(
        before=lambda world: world.agent.hold(),
        steps=[
            lambda world: world.types("can ben come?"),
            lambda world: world.types("and the other one?"),
            lambda world: world.wait(2),
            lambda world: world.agent_goes_on(),
        ],
        talks=lambda world, prompt: "No." if "ben" in prompt else "Yes.",
    ),
    "a new conversation during an answer": Case(
        before=lambda world: world.agent.hold(),
        steps=[
            lambda world: world.types("old words"),
            lambda world: world.types("/clear"),
            lambda world: world.types("new words"),
            lambda world: world.agent_goes_on(),
        ],
        talks=lambda world, prompt: "Old." if "old" in prompt else "New.",
    ),
    "a card of the conversation": Case(
        before=mira_wrote,
        steps=[
            lambda world: world.types("tell mira I'm late"),
            taps("Send"),
            lambda world: world.types("did it go?"),
        ],
        again=[taps("Send")],
        talks=late,
    ),
    "a card that is sent during the answer": Case(
        before=mira_wrote_and_answers_take_long,
        steps=[
            lambda world: world.types("tell mira I'm late"),
            taps("Send"),
            lambda world: world.wait(2),
            lambda world: world.agent_goes_on(),
        ],
        talks=late,
        again=[taps("Send")],
    ),
    "a card of a side session": Case(
        steps=[
            lambda world: world.writes(MIRA, "how was ur day"),
            lambda world: world.wait(5),
            taps("Send"),
        ],
        again=[taps("Send")],
    ),
    "a card that nobody sends": Case(
        steps=[lambda world: world.writes(MIRA, "how was ur day"), lambda world: world.wait(5)],
    ),
    "a card about a photo": Case(
        steps=[
            sends_a_photo,
            lambda world: world.wait(5),
            taps("Send"),
        ],
        again=[taps("Send")],
    ),
    "a question": Case(
        steps=[lambda world: world.types("tell ben i'm late"), taps("Your cousin")],
        again=[taps("Your cousin")],
        talks=lambda world, prompt: asks(("Which Ben?", ["From work", "Your cousin"]), then="Written."),
    ),
    "a day of learning": Case(
        before=mira_wrote,
        steps=[lambda world: world.go("2026-12-26 20:00"), lambda world: world.go("2026-12-26 21:00")],
        learns=lambda side: {"memory": CELLO, "gone": []},
        # If it stops right after it has written the memory, nobody knows any more that this was new.
        may_miss="New in my memory",
    ),
    "a look at stickers": Case(
        before=lambda world: pack(world, "wave", "luck"),
        steps=[gives],
        is_a_look=True,
        again=[gives],
        looks=lambda side: {"stickers": [{"number": 1, "shows": "a cat"}, {"number": 2, "shows": "a dog"}]},
    ),
    "a correction after a deletion": Case(
        before=a_secret_is_in_the_memory,
        steps=[she_deletes_it, lambda world: world.types("what do you know about mira?")],
        talks=lambda world, prompt: "She plays the cello.",
        looks=lambda side: {"text": CELLO},
        gone="HUSH",
    ),
    "a new conversation": Case(
        before=lambda world: world.types("old words"),
        steps=[lambda world: world.types("/clear"), lambda world: world.types("new words")],
        talks=lambda world, prompt: "Old." if "old" in prompt else "New.",
    ),
    "the first move of the memory": Case(
        before=knows_before,
        steps=[starts, lambda world: world.types("hi")],
        talks=lambda world, prompt: "Hello.",
    ),
}


# --- playing one ---


def new_world(folder: Path, case: Case) -> World:
    folder.mkdir()
    world = World(folder).ready()
    sdk = world.agent.sdk
    sdk.talks_with = lambda prompt: case.talks(world, prompt)
    sdk.learns_with, sdk.looks_with = case.learns, case.looks
    sdk.answers_with = lambda side: drafts("pretty good haha")
    case.before(world)
    world.wait(2 * MINUTE)
    return world


def settles(world: World) -> None:
    world.wait(MINUTE)


def play(folder: Path, case: Case, stops: type[Stop | AgentStop], nth: int) -> tuple[Seen, Stop | AgentStop]:
    """Everything, with the stop at this moment. With 0, it never comes."""
    world = new_world(folder, case)
    try:
        with pytest.MonkeyPatch.context() as patch:
            stop = stops(world, patch)
            stop.at_moment(nth)
            is_back = False
            for step in (*case.steps, settles):
                with suppress(Stopped):
                    step(world)
                    world.settle()
                    world.wait(10)
                if stop.happened and not is_back:
                    is_back = True
                    stop.restart()
                    for _ in range(3):
                        world.wait(MINUTE)
            for step in case.again:
                step(world)
                world.wait(MINUTE)
        return seen(world, case), stop
    finally:
        world.agent.stop()


def seen(world: World, case: Case) -> Seen:
    assert world.not_tapped() == [] and not world.events("work_failed", "update_unreadable", "write_refused")
    nothing_is_open(world)
    log = "\n".join(world.log)
    assert log and not [words for words in (*world.told, *world.got(MIRA), *world.got(OWEN)) if words and words in log]
    sdk = world.agent.sdk
    memory = world.agent.folder / "work/memory"
    roots = (world.data, world.agent.folder)
    if case.gone:
        assert not [
            path for root in roots for path in root.rglob("*") if path.is_file() and case.gone in path.read_text()
        ]
    return Seen(
        got={person: world.got(person) for person in (MIRA, OWEN)},
        told=Counter(world.told),
        prompts=[each.split("\n")[-1] for each in sdk.prompts],
        sides=len(sdk.sides),
        sessions=[[each.split("\n")[-1] for each in its] for its in sdk.sessions.values()],
        memory={path.name: path.read_text() for path in memory.iterdir()},
        files=sorted(f"{path.relative_to(root)}" for root in roots for path in root.rglob("*") if path.is_file()),
    )


def nothing_is_open(world: World) -> None:
    """Neither of the two has anything left to do, and no words lie around."""
    jobs = {path.stem for path in (world.agent.folder / "jobs").iterdir()}
    assert jobs <= {ID}, jobs
    for name, fields in {
        "state": ("asked", "over", "to_show", "dealt"),
        "questions": ("waiting", "closed"),
        "drafts": ("going",),
        "learning": ("asked",),
        "corrections": ("to_do",),
    }.items():
        path = world.data / f"agent/{name}.json"
        state = json.loads(path.read_text()) if path.exists() else {}
        assert not any(state.get(each) for each in fields), (name, state)


@pytest.mark.parametrize("stops", [Stop, AgentStop], ids=["bot", "agent"])
@pytest.mark.parametrize("name", CASES)
def test_after_a_stop_at_any_moment_everything_is_done_and_done_once(
    tmp_path: Path, name: str, stops: type[Stop | AgentStop]
) -> None:
    case = CASES[name]
    whole, _ = play(tmp_path / "0", case, stops, 0)
    wrong = {}
    for nth in range(1, 400):
        try:
            now, stop = play(tmp_path / str(nth), case, stops, nth)
        except AssertionError as error:
            wrong[nth] = [str(error)[:300]]
            continue
        if not stop.happened:
            break
        wrong[nth] = wrong_in(case, now, whole, stop.in_work if isinstance(stop, AgentStop) else 0)
    found = "\n".join(f"{nth}: {each}" for nth, each in wrong.items() if each)
    assert not found, found
    assert nth > case.at_least


def wrong_in(case: Case, now: Seen, whole: Seen, in_work: int) -> list[str]:
    """`in_work`: so many pieces of work were going on when the agent stopped: Claude was asked, and there was no end yet.
    Then what Claude said is lost, so this is the only case in which it is asked again."""
    found = []
    is_unclear = any(UNCLEAR in each for each in now.told)  # Telegram may have the message, so it never goes again.
    for person, texts in whole.got.items():
        if now.got[person] != texts and not (is_unclear and now.got[person] == []):
            found.append(f"got {now.got[person]}")
    if missing := [each for each in whole.told - now.told if not case.may_miss or case.may_miss not in each]:
        found.append(f"not told: {missing}")
    # A stop after Telegram has a message for the owner, and before the bot knows it, leaves it there twice.
    if len(more := [each for each in (now.told - whole.told).elements() if OVER not in each]) > 1:
        found.append(f"told too much: {more}")
    paid, needed = len(now.prompts) + now.sides, len(whole.prompts) + whole.sides
    if not needed <= paid <= needed + in_work + case.is_a_look:
        found.append(f"paid {paid} times and not {needed}")
    if [*dict.fromkeys(now.prompts)] != [*dict.fromkeys(whole.prompts)]:
        found.append(f"asked {now.prompts}")
    if [[*dict.fromkeys(each)] for each in now.sessions] != whole.sessions:
        found.append(f"sessions {now.sessions}")
    if now.memory != whole.memory:
        found.append(f"memory {now.memory}")
    if differ := [each for each in {*now.files} ^ {*whole.files} if ID not in each and f"/{STICKERS}/" not in each]:
        found.append(f"files {differ}")
    return found
