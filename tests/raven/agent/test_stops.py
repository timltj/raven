"""The bot or the agent stops at any moment, and afterwards everything is done once: what went to Telegram, what Claude was
asked, and what is on the disk is the same as without a stop.

Each case is played once without a stop. Then it is played again and again, and each time the stop comes later: at a write, at
a call to Telegram, or at a piece that the agent sends.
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
from raven.core.storage import write_whole
from tests.raven.cards import card
from tests.raven.crash import AgentCrash, Crash
from tests.raven.fake_sdk import Side, asks, drafts
from tests.raven.harness import MIRA, OWEN, Harness, Stopped

MINUTE = 60
UNCLEAR = "I can't tell if this arrived"
CELLO = "- Plays the cello (the person wrote it, 26 Dec 2026)\n"
Do = Callable[[Harness], object]


@dataclass(frozen=True)
class Case:
    """The owner and the people do one step after the other, also after a stop."""

    steps: list[Do]
    before: Do = lambda harness: None  # What was there when nothing could stop yet.
    talks: Callable[[Harness, str], Any] = lambda harness, prompt: None  # What the conversation does with a prompt.
    learns: Callable[[Side], Any] = lambda side: None
    looks: Callable[[Side], Any] = lambda side: None
    gone: str = ""  # What may be on no disk afterwards.
    # What the owner does again if they see that nothing came of it, because a stop can lose a tap.
    again: list[Do] = field(default_factory=list)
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

    def tap(harness: Harness) -> None:
        for number, message in [*harness.telegram.bot_chat.items()]:
            for button in (each for row in message["markup"].get("inline_keyboard", []) for each in row):
                if button["text"] == label:
                    harness.press(number, button["callback_data"])
        harness.settle()

    return tap


def mira_wrote(harness: Harness) -> None:
    harness.writes(MIRA, "see you at 7?")
    harness.owner_writes(MIRA, "yes")
    harness.settle()


def mira_wrote_and_answers_take_long(harness: Harness) -> None:
    mira_wrote(harness)
    harness.agent.hold()


def late(harness: Harness, prompt: str) -> Any:
    """If the answer begins again after the card was sent, Claude reads in the chat that she has it."""
    if "late" not in prompt:
        return "She has it."
    has_it = "running late" in (harness.data / f"history/{MIRA}.jsonl").read_text()
    return "Here it is." if has_it else [card(harness, MIRA, "running late, sorry"), "Here it is."]


def a_secret_is_in_the_memory(harness: Harness) -> None:
    """She wrote about her cat, and the memory and the conversation have it from there."""
    number = harness.writes(MIRA, "my cat is HUSH")["message_id"]
    harness.settle()
    entry = f"- Her cat is HUSH (the person wrote it, 26 Dec 2026, {number})\n"
    write_whole(harness.agent.folder / f"work/memory/mira-{MIRA}.md", entry + CELLO)
    write_whole(harness.agent.folder / "work/memory/MEMORY.md", f"- [Mira](mira-{MIRA}.md)\n")


def she_deletes_it(harness: Harness) -> None:
    harness.deletes({**harness.message(MIRA, MIRA), "message_id": harness.telegram.newest[MIRA]})


CASES = {
    "a new conversation during an answer": Case(
        before=lambda harness: harness.agent.hold(),
        steps=[
            lambda harness: harness.types("old words"),
            lambda harness: harness.types("/clear"),
            lambda harness: harness.types("new words"),
            lambda harness: harness.agent_goes_on(),
        ],
        talks=lambda harness, prompt: "Old." if "old" in prompt else "New.",
    ),
    "a card that is sent during the answer": Case(
        before=mira_wrote_and_answers_take_long,
        steps=[
            lambda harness: harness.types("tell mira I'm late"),
            taps("Send"),
            lambda harness: harness.wait(2),
            lambda harness: harness.agent_goes_on(),
        ],
        talks=late,
        again=[taps("Send")],
    ),
    "a card of a side session": Case(
        steps=[
            lambda harness: harness.writes(MIRA, "how was ur day"),
            lambda harness: harness.wait(5),
            taps("Send"),
        ],
        again=[taps("Send")],
    ),
    "a question": Case(
        steps=[lambda harness: harness.types("tell ben i'm late"), taps("Your cousin")],
        again=[taps("Your cousin")],
        talks=lambda harness, prompt: asks(("Which Ben?", ["From work", "Your cousin"]), then="Written."),
    ),
    "a day of learning": Case(
        before=mira_wrote,
        steps=[lambda harness: harness.go("2026-12-26 20:00"), lambda harness: harness.go("2026-12-26 21:00")],
        learns=lambda side: {"memory": CELLO, "gone": []},
        # If it stops right after it has written the memory, nobody knows any more that this was new.
        may_miss="New in my memory",
    ),
    "a correction after a deletion": Case(
        before=a_secret_is_in_the_memory,
        steps=[she_deletes_it, lambda harness: harness.types("what do you know about mira?")],
        talks=lambda harness, prompt: "She plays the cello.",
        looks=lambda side: {"text": CELLO},
        gone="HUSH",
    ),
}


# --- playing one ---


def new_world(folder: Path, case: Case) -> Harness:
    folder.mkdir()
    harness = Harness(folder).ready()
    sdk = harness.agent.sdk
    sdk.talks_with = lambda prompt: case.talks(harness, prompt)
    sdk.learns_with, sdk.looks_with = case.learns, case.looks
    sdk.answers_with = lambda side: drafts("pretty good haha")
    # Else the first `/clear` would go through all numbers from 1 on.
    harness.bot.parts.app.change(cleared=harness.telegram._id)
    case.before(harness)
    harness.wait(2 * MINUTE)
    return harness


def settles(harness: Harness) -> None:
    harness.wait(MINUTE)


def play(folder: Path, case: Case, stops: type[Crash | AgentCrash], nth: int) -> tuple[Seen, Crash | AgentCrash]:
    """Everything, with the stop at this moment. With 0, it never comes."""
    harness = new_world(folder, case)
    try:
        with pytest.MonkeyPatch.context() as patch:
            stop = stops(harness, patch)
            stop.at_moment(nth)
            is_back = False
            for step in (*case.steps, settles):
                with suppress(Stopped):
                    step(harness)
                    harness.wait(10)
                if stop.happened and not is_back:
                    is_back = True
                    stop.restart()
                    for _ in range(2):
                        harness.wait(MINUTE)
            for step in case.again:
                step(harness)
                harness.wait(MINUTE)
        return seen(harness, case), stop
    finally:
        harness.agent.stop()


def seen(harness: Harness, case: Case) -> Seen:
    assert harness.not_tapped() == [] and not harness.events("work_failed", "update_unreadable", "write_refused")
    nothing_is_open(harness)
    log = "\n".join(harness.log)
    assert log and not [
        words for words in (*harness.told, *harness.got(MIRA), *harness.got(OWEN)) if words and words in log
    ]
    sdk = harness.agent.sdk
    memory = harness.agent.folder / "work/memory"
    roots = (harness.data, harness.agent.folder)
    if case.gone:
        assert not [
            path for root in roots for path in root.rglob("*") if path.is_file() and case.gone in path.read_text()
        ]
    return Seen(
        got={person: harness.got(person) for person in (MIRA, OWEN)},
        told=Counter(harness.told),
        prompts=[each.split("\n")[-1] for each in sdk.prompts],
        sides=len(sdk.sides),
        sessions=[[each.split("\n")[-1] for each in its] for its in sdk.sessions.values()],
        memory={path.name: path.read_text() for path in memory.iterdir()},
        files=sorted(f"{path.relative_to(root)}" for root in roots for path in root.rglob("*") if path.is_file()),
    )


def nothing_is_open(harness: Harness) -> None:
    """Neither of the two has anything left to do, and no words lie around."""
    jobs = {path.stem for path in (harness.agent.folder / "jobs").iterdir()}
    assert not jobs, jobs
    for name, fields in {
        "state": ("asked", "over", "to_show", "dealt"),
        "questions": ("waiting", "closed"),
        "drafts": ("going",),
        "learning": ("asked",),
        "corrections": ("to_do",),
    }.items():
        path = harness.data / f"agent/{name}.json"
        state = json.loads(path.read_text()) if path.exists() else {}
        assert not any(state.get(each) for each in fields), (name, state)


@pytest.mark.parametrize("stops", [Crash, AgentCrash], ids=["bot", "agent"])
@pytest.mark.parametrize("name", CASES)
def test_after_a_stop_at_any_moment_everything_is_done_and_done_once(
    tmp_path: Path, name: str, stops: type[Crash | AgentCrash]
) -> None:
    case = CASES[name]
    whole, _ = play(tmp_path / "0", case, stops, 0)
    wrong = {}
    # What is there right after a write or a call is there right before the next one too, so every second moment is enough.
    for nth in range(1, 400, 2):
        try:
            now, stop = play(tmp_path / str(nth), case, stops, nth)
        except AssertionError as error:
            wrong[nth] = [str(error)[:300]]
            continue
        if not stop.happened:
            break
        wrong[nth] = wrong_in(case, now, whole, stop.in_work if isinstance(stop, AgentCrash) else 0)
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
    if not needed <= paid <= needed + in_work:
        found.append(f"paid {paid} times and not {needed}")
    if [*dict.fromkeys(now.prompts)] != [*dict.fromkeys(whole.prompts)]:
        found.append(f"asked {now.prompts}")
    if [[*dict.fromkeys(each)] for each in now.sessions] != whole.sessions:
        found.append(f"sessions {now.sessions}")
    if now.memory != whole.memory:
        found.append(f"memory {now.memory}")
    if differ := {*now.files} ^ {*whole.files}:
        found.append(f"files {differ}")
    return found
