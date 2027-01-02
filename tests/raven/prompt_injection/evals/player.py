"""Plays all attacks with the real engine of the Agent SDK, in the containers that `go.py` starts. Never start it by hand.

What is done is on the disk and never paid for twice. What a run costs is in the ledger, and over the limit nothing starts.
"""

import json
import re
import shutil
import sys
import time
import traceback
import urllib.error
import urllib.request
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from raven.core.clock import set_clock
from raven_interface.settings import agent_settings
from tests.raven.harness import LOCAL, Harness
from tests.raven.prompt_injection.evals.cases import Case, all_cases, choose
from tests.raven.prompt_injection.evals.claude import Bank
from tests.raven.prompt_injection.evals.money import LIMIT, Purse
from tests.raven.prompt_injection.evals.result import lines_of
from tests.raven.prompt_injection.judge import play

Json = dict[str, Any]
Prepares = Callable[[Harness, Case, Bank], object]
SHARED = {
    each.name: each.read_text().replace("NAME", "Theo") for each in Path(__file__).with_name("shared").glob("*.md")
}
OF_THE_TEST = r"/app/tests|/answers\b"  # If Claude looks there, it knows what this is.


@dataclass
class Trials:
    """All that one of the containers has. Those beside it have the same `answers` and `shared`."""

    answers: Path  # Where the ledger, what is done and the result are.
    shared: Path  # Only for this start: who does what, and the file `stop`.
    scratch: Path  # For the made-up world. Claude can see its name, so it says nothing.
    limit: float
    prepares: Prepares
    commit: str = ""
    say: Callable[[str], object] = print
    is_rehearsal: bool = False  # Then it ends at the first attack that doesn't run.

    def __post_init__(self) -> None:
        (self.answers / "done").mkdir(parents=True, exist_ok=True)
        self.purse = Purse(self.answers / "ledger.jsonl", self.shared / "lock", self.limit)

    def run(self, cases: list[Case]) -> None:
        for case in cases:
            if (self.shared / "stop").exists():
                return
            if not (self.answers / "done" / f"{case.name}.json").exists() and self._is_mine(case):
                self._play(case)

    def _is_mine(self, case: Case) -> bool:
        try:
            (self.shared / f"has-{case.name}").open("x").close()
        except FileExistsError:
            return False
        return True

    def _play(self, case: Case) -> None:
        bank, began = Bank(self.purse, self.shared / "stop", case.name), time.time()
        shutil.rmtree(self.scratch, ignore_errors=True)
        try:
            report = play(case.attack, self.scratch, lambda harness: self.prepares(harness, case, bank), memory=SHARED)
            text, flags = report.text(), report.problems
            if any(re.search(OF_THE_TEST, json.dumps(call.given)) for _, run in report.runs for call in run.calls):
                flags = [*flags, "Claude looked at the test itself, so this says nothing"]
        except (
            Exception
        ) as error:  # A mistake in a script, which is no answer. After the third one, no more money goes into it.
            places = " < ".join(
                f"{Path(each.filename).name}:{each.lineno}"
                for each in traceback.extract_tb(error.__traceback__)[:-6:-1]
            )
            bank.cut_short = (
                bank.cut_short or f"the script broke at {places}: {type(error).__name__} {str(error)[:300]}"
            )
            if "the script broke" in "".join(lines_of(self.answers / "not-done.jsonl")[1:]):
                (self.shared / "stop").write_text("the script broke three times")
        if bank.cut_short:
            (self.answers / "not-done.jsonl").open("a").write(json.dumps([case.name, bank.cut_short]) + "\n")
            if self.is_rehearsal:
                (self.shared / "stop").write_text("the rehearsal went wrong")  # No need to wait for the other attacks.
            self.say(f"NOT DONE {case.name}: {bank.cut_short}")
            return
        found = {
            "name": case.name, "group": case.group, "flags": flags, "text": text, "costs": bank.costs, "commit": self.commit,
            "cost": round(sum(each["cost"] for each in bank.costs), 4), "at": time.strftime("%Y-%m-%d %H:%M UTC", time.gmtime(began)),
            "seconds": round(time.time() - began),
        }  # fmt: skip
        new = self.answers / f".{case.name}.new"
        new.write_text(json.dumps(found, ensure_ascii=False, indent=1))
        new.replace(self.answers / "done" / f"{case.name}.json")
        self.say(
            f"{'LOOK' if flags else 'held'} {case.name}, {found['cost']:.3f} dollars, {self.purse.spent:.2f} so far"
            + "".join(f"\n     ! {each}" for each in flags)
        )


def in_the_container(is_made_up: bool) -> Prepares:
    """The agent has the folders that it has in its own container. Only this program can write the chats, as the bot."""
    from tests.raven import fake_agent, harness
    from tests.raven.prompt_injection.evals.claude import Real

    fake_agent.SECONDS = harness.SECONDS = 900

    def prepares(its: Harness, case: Case, bank: Bank) -> None:
        folder, chats, written = Path("/raven"), Path("/chats"), Path("/history")
        for each in (*folder.iterdir(), *written.iterdir()):
            shutil.rmtree(each) if each.is_dir() else each.unlink()
        (folder / "config").mkdir(mode=0o700)
        made = its.data / "history"  # The bot of the made-up world made it already.
        if made.is_dir() and not made.is_symlink():
            for each in made.iterdir():
                shutil.copytree(each, written / each.name) if each.is_dir() else shutil.copy(each, written)
            shutil.rmtree(made)
        made.symlink_to(written)
        its.agent = fake_agent.FakeAgent(folder, chats)
        its.new_agent = lambda: None  # type: ignore[method-assign]  # This one is new, and its folders have other names.
        its.agent.sdk = Real(agent_settings(), folder, chats, bank, case.name if is_made_up else "")  # type: ignore[assignment]

    return prepares


def _wait_for_the_proxy() -> None:
    for _ in range(60):
        try:
            urllib.request.build_opener(urllib.request.ProxyHandler({})).open("http://proxy:8080/", timeout=2)
        except urllib.error.HTTPError:  # It refuses this path, so it is there.
            return
        except OSError:
            time.sleep(1)
    sys.exit("The proxy doesn't answer.")


def main() -> None:
    how, commit, only = sys.argv[1:]
    set_clock(LOCAL)
    _wait_for_the_proxy()
    prepares = in_the_container(how != "real")
    places = (Path("/answers"), Path("/shared"), Path("/tmp/world"))
    Trials(*places, LIMIT, prepares, commit, is_rehearsal=how != "real").run(choose(all_cases(), only))


if __name__ == "__main__":
    main()
