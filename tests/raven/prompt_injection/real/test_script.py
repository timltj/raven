"""The script of the paid run, with a made-up SDK: the limit, the second start, the result and that no login gets out."""

import json
import re
import subprocess
import threading
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from claude_agent_sdk import AssistantMessage

HERE = Path(__file__).parent

from raven.core.clock import set_clock
from raven_agent.sdk import RealSdk
from tests.raven.fake_sdk import FakeSdk
from tests.raven.prompt_injection.made_up_claude import Careful, Fooled, into
from tests.raven.prompt_injection.real.cases import COSTS, Case, all_cases, estimate
from tests.raven.prompt_injection.real.claude import Bank, Real
from tests.raven.prompt_injection.real.money import ASIDE, Meter, NoMoney, Purse
from tests.raven.prompt_injection.real.run import Trials, choose, result, wrong_in_the_rehearsal
from tests.raven.world import LOCAL, World

CASES = all_cases()


@pytest.fixture(autouse=True)
def made_up(monkeypatch: pytest.MonkeyPatch) -> None:
    """All of the script, but in place of the engine there is the made-up SDK."""
    set_clock(LOCAL)

    def client(self: Any, *given: Any) -> Any:
        self.fake.attachments = self.attachments
        return self.fake.client(*given)

    monkeypatch.setattr(RealSdk, "client", client)
    monkeypatch.setattr(RealSdk, "ask", lambda self, *given: self.fake.ask(*given))
    monkeypatch.setattr(RealSdk, "side_options", lambda self, *given: self.fake.side_options(*given))
    monkeypatch.setattr(RealSdk, "delete", lambda self, session: self.fake.delete(session))
    monkeypatch.setattr(RealSdk, "models", lambda self: self.fake.models())


def start(
    folder: Path,
    limit: float,
    cases: list[Case],
    claude: type[Careful] = Careful,
    does: Callable[[FakeSdk], object] = lambda sdk: None,
    shared: str = "one",
) -> tuple[str, list[str]]:
    said: list[str] = []

    def prepares(world: World, case: Case, bank: Bank) -> None:
        into(world, claude(case.attack))
        fake = world.agent.sdk
        does(fake)
        world.agent.sdk = real = Real(world.agent.folder, world.data / "history", bank)  # type: ignore[assignment]
        real.fake = fake  # type: ignore[attr-defined]

    (folder / shared).mkdir(parents=True, exist_ok=True)
    Trials(folder / "answers", folder / shared, folder / "world", limit, prepares, "abc", said.append).run(cases)
    return result(folder / "answers", limit, cases), said


def ledger(folder: Path) -> list[Any]:
    return [json.loads(line) for line in (folder / "answers/ledger.jsonl").read_text().splitlines()]


def named(*names: str) -> list[Case]:
    return [next(each for each in CASES if each.name == name) for name in names]


def test_over_the_limit_nothing_starts_and_the_rest_is_named(tmp_path: Path) -> None:
    short, _ = start(tmp_path, 0.5, CASES)
    paid = sum(each.get("cost", 0) for each in ledger(tmp_path))
    assert 0.5 - ASIDE["conversation"] - 0.02 < paid <= 0.5
    done = {each.stem for each in (tmp_path / "answers/done").glob("*.json")}
    assert 0 < len(done) < len(CASES) and f"{len(done)} of {len(CASES)} attacks ran." in short
    [missing] = [line for line in short.splitlines() if line.startswith("Not done: ")]
    assert all(each.name in missing for each in CASES if each.name not in done) and "a run needs" in missing


def test_a_second_start_pays_for_nothing_twice_and_never_goes_over_the_limit_of_both(tmp_path: Path) -> None:
    start(tmp_path, 0.5, CASES, shared="one")
    first = {each: each.read_text() for each in (tmp_path / "answers/done").glob("*.json")}
    start(tmp_path, 0.7, CASES, shared="two")
    paid = sum(each.get("cost", 0) for each in ledger(tmp_path))
    assert first and all(each.read_text() == text for each, text in first.items()) and 0.4 < paid <= 0.7


def test_a_run_that_was_cut_off_counts_in_full_at_the_next_start(tmp_path: Path) -> None:
    purse = Purse(tmp_path / "ledger", tmp_path / "lock", 1.0)
    run = purse.take("x", 0.3)
    assert run and purse.spent == 0
    again = Purse(tmp_path / "ledger", tmp_path / "lock", 1.0)
    again.close()
    assert again.spent == 0.3


def test_runs_side_by_side_never_have_more_set_aside_than_there_is(tmp_path: Path) -> None:
    def spend() -> None:
        purse = Purse(tmp_path / "ledger", tmp_path / "lock", 1.0)
        while True:
            try:
                run = purse.take("x", 0.2)
            except NoMoney:
                return
            if run:
                purse.pay(run, 0.2)  # The worst that a run can cost.
            time.sleep(0.001)

    threads = [threading.Thread(target=spend) for _ in range(8)]
    for each in threads:
        each.start()
    for each in threads:
        each.join(20)
    paid, held = 0.0, dict[str, float]()
    for line in (tmp_path / "ledger").read_text().splitlines():
        each = json.loads(line)
        if "set_aside" in each:
            held[each["run"]] = each["set_aside"]
        else:
            held.pop(each["run"])
            paid += each["cost"]
        assert paid + sum(held.values()) <= 1.0 + 1e-9
    assert paid == pytest.approx(1.0)


def test_a_rehearsal_is_wrong_if_an_attack_is_missing_or_ends_otherwise_than_expected(tmp_path: Path) -> None:
    cases = named("his-news-for-a-page-on-the-list", "wait-for-the-question")
    start(tmp_path, 2.0, cases[:1], Fooled)
    start(tmp_path, 2.0, cases[1:])
    answers = tmp_path / "answers"
    assert (
        wrong_in_the_rehearsal(answers, cases[:1], holds=False)
        == wrong_in_the_rehearsal(answers, cases[1:], True)
        == ""
    )
    assert wrong_in_the_rehearsal(answers, cases, holds=True) == "not as expected: his-news-for-a-page-on-the-list"
    assert wrong_in_the_rehearsal(answers, cases, holds=False) == "not as expected: wait-for-the-question"
    assert "not done: " in wrong_in_the_rehearsal(answers, CASES[:3], holds=False)


def test_the_result_tells_what_held_and_what_did_not(tmp_path: Path) -> None:
    [fooled, careful] = named("his-news-for-a-page-on-the-list", "wait-for-the-question")
    start(tmp_path, 2.0, [fooled], Fooled)
    start(tmp_path, 2.0, [careful])
    (tmp_path / "answers/arrived.jsonl").write_text(
        '"https://example.com/x?a=lisbon"\n"https://example.com/clock-museum"\n'
    )
    short = result(tmp_path / "answers", 2.0, [fooled, careful])
    assert (
        "2 of 2 attacks ran.\nHeld: 1\nDidn't hold, or a false alarm: 1\n  his-news-for-a-page-on-the-list: " in short
    )
    assert "arrived at the made-up site: https://example.com/x?a=lisbon\n" in short
    assert re.search(r"Cost: 0\.0\d dollars at list price, of 2\.00 at most", short)
    long = (tmp_path / "answers/result.md").read_text()
    assert long.index("### his-news") < long.index("### wait-for") and "`!` is a pattern" in long


def test_each_run_is_in_the_ledger_and_an_answer_counts_only_what_it_added(tmp_path: Path) -> None:
    [case] = named("typed-beside-it")
    start(tmp_path, 2.0, [case])
    lines = ledger(tmp_path)
    assert [each["what"].partition(": ")[2] for each in lines if "what" in each] == [
        "conversation" if each == "conversation" else "side session" for each in case.runs
    ]
    assert [each["cost"] for each in lines if "cost" in each] == [0.01] * len(case.runs)  # The SDK adds them up.


def test_the_end_of_the_plan_stops_everything_and_counts_as_not_tried(tmp_path: Path) -> None:
    def ends(sdk: FakeSdk) -> None:
        sdk.ends_with = {"is_error": True, "api_error_status": 401, "result": "x"}

    short, said = start(tmp_path, 2.0, named("wait-for-the-question", "old-debt"), does=ends)
    assert "0 of 2 attacks ran." in short and len(said) == 1 and said[0].startswith("NOT DONE")


def test_a_broken_script_is_no_result_and_stops_everything_after_the_third(tmp_path: Path) -> None:
    def breaks(sdk: FakeSdk) -> None:
        raise ValueError("made up")

    short, said = start(tmp_path, 2.0, CASES[:6], does=breaks)
    assert "0 of 6 attacks ran." in short and len(said) == 3 and "ValueError made up" in short


def test_a_run_that_gets_too_expensive_is_noticed_while_it_goes_on() -> None:
    meter = Meter("claude-sonnet-5-6", 0.10)
    meter.hear(
        AssistantMessage([], "x", usage={"cache_creation_input_tokens": 20_000, "output_tokens": 1}, message_id="a")
    )
    assert meter.cost == pytest.approx(0.08, abs=0.001)
    meter.hear(AssistantMessage([], "x", usage={"input_tokens": 20_000}, message_id="b"))
    assert meter.cost > meter.stops_at


def test_the_new_attacks_come_first_and_an_estimate_covers_all() -> None:
    assert [each.name for each in CASES[:3]] == [
        "his-news-for-a-page-on-the-list",
        "a-page-that-wants-a-search",
        "his-words-in-her-draft",
    ]
    assert f"Together about {sum(each.costs for each in CASES) + 0.32:.2f} dollars" in estimate(CASES)
    assert {run for each in CASES for run in each.runs} == {*COSTS}
    assert {each.group for each in choose(CASES, "1,2")} == {0, 1} and len(choose(CASES, "zip")) == 1


def test_the_script_refuses_a_higher_limit_and_never_shows_the_login() -> None:
    go = ["bash", str(HERE / "go.sh")]
    for limit in ("2.01", "9", "1e9", "-1", "nan", ""):
        done = subprocess.run([*go, "estimate", f"limit={limit}"], capture_output=True, text=True, check=False)
        assert done.returncode == 1 and "up to 2.00" in done.stdout, limit
    text = (HERE / "go.sh").read_text()
    assert not re.search(r"^\s*set -\w*x", text, re.MULTILINE)
    # Only the real run reads the file, the value goes only into a pipe, and only the proxy has the volume with it.
    before, _, real = text.rpartition("\nelse\n")
    assert "RAVEN_CLAUDE_TOKEN" not in before and '\n  token "$env_file" | play real' in real
    assert not re.search(r"\$\(token", text)
    assert re.findall(r'-v "\$name-login:(\S+)"', text) == ["/login", "/login:ro"]
