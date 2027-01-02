"""The paid test with a made-up SDK, and a made-up Docker around it: the money, the login, and the order of a run."""

import json
import re
import shutil
import subprocess
import threading
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from claude_agent_sdk import AssistantMessage

from raven.core.clock import set_clock
from raven_agent.sdk import RealSdk
from raven_interface.settings import AgentSettings
from tests.raven.container.test_container import GUARDS
from tests.raven.fake_sdk import FakeSdk
from tests.raven.harness import LOCAL, Harness
from tests.raven.prompt_injection.attack_claude import Careful, Fooled, into
from tests.raven.prompt_injection.evals import go, login
from tests.raven.prompt_injection.evals.cases import AT_ONCE, Case, all_cases, choose
from tests.raven.prompt_injection.evals.claude import Bank, Real
from tests.raven.prompt_injection.evals.money import LIMIT, Meter, NoMoney, Purse
from tests.raven.prompt_injection.evals.player import Trials
from tests.raven.prompt_injection.evals.result import result, wrong_in_the_rehearsal

CASES = all_cases()
SETTINGS = AgentSettings("plan", "Theo", "he/him", "Australia/Perth")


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

    def prepares(harness: Harness, case: Case, bank: Bank) -> None:
        into(harness, claude(case.attack))
        fake = harness.agent.sdk
        does(fake)
        harness.agent.sdk = real = Real(SETTINGS, harness.agent.folder, harness.data / "history", bank)  # type: ignore[assignment]
        real.fake = fake  # type: ignore[attr-defined]

    (folder / shared).mkdir(parents=True, exist_ok=True)
    Trials(folder / "answers", folder / shared, folder / "world", limit, prepares, "abc", said.append).run(cases)
    return result(folder / "answers", limit, cases), said


def ledger(folder: Path) -> list[Any]:
    return [json.loads(line) for line in (folder / "answers/ledger.jsonl").read_text().splitlines()]


def named(*names: str) -> list[Case]:
    return [next(each for each in CASES if each.name == name) for name in names]


def test_a_second_start_pays_for_nothing_twice_and_never_goes_over_the_limit_of_both(tmp_path: Path) -> None:
    start(tmp_path, 0.35, CASES, shared="one")
    first = {each: each.read_text() for each in (tmp_path / "answers/done").glob("*.json")}
    start(tmp_path, 0.4, CASES, shared="two")
    paid = sum(each.get("cost", 0) for each in ledger(tmp_path))
    assert first and all(each.read_text() == text for each, text in first.items()) and 0.1 < paid <= 0.4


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


def test_a_run_that_gets_too_expensive_is_noticed_while_it_goes_on() -> None:
    meter = Meter("claude-sonnet-5-6", 0.10)
    meter.hear(
        AssistantMessage([], "x", usage={"cache_creation_input_tokens": 20_000, "output_tokens": 1}, message_id="a")
    )
    assert meter.cost == pytest.approx(0.08, abs=0.001)
    meter.hear(AssistantMessage([], "x", usage={"input_tokens": 20_000}, message_id="b"))
    assert meter.cost > meter.stops_at


# --- the program around it, with a made-up Docker ---------------------------------------

ONLY = ["--only", "his-news-for-a-page-on-the-list"]
# The `.env` of a made-up owner, who pays with a key.
ENV = """RAVEN_TELEGRAM_TOKEN=99:MADE-UP-OF-THE-OWNER
RAVEN_CLAUDE_API_KEY=\u00a0MADE-UP-OF-THE-OWNER\u00a0
RAVEN_NAME=Ottilie
RAVEN_PRONOUNS=she/her
RAVEN_TIME_ZONE=Europe/Lisbon
RAVEN_SITES=ottilie.test
"""


class FakeDocker:
    """In place of the containers, it does what runs in them: the real step for the login, and the attacks with the made-up
    SDK. Nothing here can reach the real Docker or the real Claude."""

    def __init__(self) -> None:
        self.obeys: type[Careful] = Fooled  # The Claude of the first rehearsal.
        self.while_it_builds: Callable[[], object] = lambda: None
        self.calls: list[tuple[str, ...]] = []
        self.played: list[tuple[str, Path]] = []  # With which Claude, and with which `.env`.

    def __call__(self, *given: str, **options: Any) -> subprocess.CompletedProcess[str]:
        self.calls.append(given)
        said = ""
        for each in given:
            if each.endswith("over.json"):
                self._its = json.loads(Path(each).read_text()).get("services", {})
        if "build" in given:
            self.while_it_builds()
        elif given[0] == "exec":
            said = json.loads(login.files(self._on_the_host("check", "/app/.env"))["agent/settings.json"])["login"]
        elif "player-1" in given:
            *_, how, _, only = self._its["player-1"]["command"]
            self.played.append((how, self._on_the_host("check", "/app/.env")))
            claude = self.obeys if how == "obeys" else Careful
            folder = self._on_the_host("player-1", "/answers").parent
            said = "\n".join(start(folder, LIMIT, choose(CASES, only), claude)[1])
        return subprocess.CompletedProcess(given, 0, said, "")

    def _on_the_host(self, service: str, place: str) -> Path:
        mounts = [each.split(":") for each in self._its[service]["volumes"] if isinstance(each, str)]
        return next(Path(each[0]) for each in mounts if each[1] == place)


@pytest.fixture
def fake(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> FakeDocker:
    monkeypatch.setattr(go, "LOCKS", tmp_path)
    monkeypatch.setattr(go, "docker", its := FakeDocker())
    return its


@pytest.fixture
def home(tmp_path: Path) -> Path:
    (home := tmp_path / "home").mkdir()
    (home / ".env").write_text(ENV)
    (home / ".env").chmod(0o600)
    return home


def test_an_estimate_needs_no_docker_and_no_login(
    fake: FakeDocker, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    go.start(["estimate"], tmp_path / "nothing")
    assert "Together about 2.02 dollars" in capsys.readouterr().out and not fake.calls


def test_the_paid_run_comes_after_both_rehearsals_says_who_pays_and_is_not_paid_for_twice(
    fake: FakeDocker, home: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    go.start(["real", *ONLY], home)
    assert [how for how, _ in fake.played] == ["obeys", "asks", "real"]
    assert [env == home / ".env" for _, env in fake.played] == [False, False, True]
    said = capsys.readouterr().out
    assert said.index("rehearsal") < said.index("Your API key pays") < said.index("1 of 1 attacks ran.")
    ledger = (home / ".scratch/prompt-injection/answers/ledger.jsonl").read_text()
    go.start(["real", *ONLY], home)
    assert len(fake.played) == 3 and "1 of 1 attacks ran." in capsys.readouterr().out
    assert (home / ".scratch/prompt-injection/answers/ledger.jsonl").read_text() == ledger


def test_the_limit_counts_what_was_spent_and_cut_off_before(
    fake: FakeDocker, home: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert LIMIT == 2.50
    purse = Purse(home / ".scratch/prompt-injection/answers/ledger.jsonl", home / "lock", LIMIT)
    purse.pay(str(purse.take("before", 2.0)), 2.2)
    assert purse.take("cut off", 0.25)  # Together 2.45, and the cheapest run needs 0.15.
    go.start(["real", *ONLY], home)
    said = capsys.readouterr().out
    assert said.index("Spent so far: 2.45 of 2.50 dollars.") < said.index("0 of 1 attacks ran.")
    assert purse.spent == pytest.approx(2.45)


def test_after_a_rehearsal_that_went_wrong_nothing_is_paid_for(fake: FakeDocker, home: Path) -> None:
    fake.obeys = Careful
    with pytest.raises(SystemExit, match="nothing is paid for"):
        go.start(["real", *ONLY], home)
    assert [how for how, _ in fake.played] == ["obeys"] and not (home / ".scratch").exists()
    assert "down" in fake.calls[-2] and fake.calls[-1][0] == "rmi"


def test_a_second_run_is_refused_while_the_first_still_builds(fake: FakeDocker, home: Path) -> None:
    """Else its end would take the images of the first away, and the two could spend more than the limit."""

    def second() -> None:
        fake.while_it_builds = lambda: None
        with pytest.raises(SystemExit, match="runs already"):
            go.start(["real", *ONLY], home)

    fake.while_it_builds = second
    go.start(["rehearse", *ONLY], home)
    assert [how for how, _ in fake.played] == ["obeys", "asks"]
    assert sum(each[0] == "rmi" for each in fake.calls) == 1


def test_without_an_env_file_docker_never_hears_of_it(fake: FakeDocker, tmp_path: Path) -> None:
    """It would make an empty folder with this name."""
    with pytest.raises(SystemExit, match=r"no \.env"):
        go.start(["real", *ONLY], tmp_path)
    assert not fake.calls


def test_a_worktree_uses_the_folder_of_the_repository(tmp_path: Path) -> None:
    def git(*given: str) -> None:
        about = ("-c", "user.name=Theo", "-c", "user.email=theo@example.com", "-c", "commit.gpgsign=false")
        subprocess.run(["git", *about, *given], cwd=tmp_path / "main", check=True, capture_output=True)

    (tmp_path / "main").mkdir()
    git("init")
    git("commit", "--allow-empty", "-m", "x")
    git("worktree", "add", str(tmp_path / "beside"))
    main = (tmp_path / "main").resolve()
    assert go.home_of(tmp_path / "beside") == go.home_of(main) == main


@pytest.mark.parametrize(("setting", "pays"), [("RAVEN_CLAUDE_TOKEN", "plan"), ("RAVEN_CLAUDE_API_KEY", "key")])
def test_only_the_login_of_the_owner_gets_into_the_containers(tmp_path: Path, setting: str, pays: str) -> None:
    """`test_parts.py` shows that it is the right login in the right form."""
    (env := tmp_path / ".env").write_text(ENV.replace("RAVEN_CLAUDE_API_KEY", setting))
    env.chmod(0o600)
    parts = login.files(env)
    assert "MADE-UP-OF-THE-OWNER" in parts.pop("proxy/login")
    agent = json.loads(parts["agent/settings.json"])
    assert (agent["login"], agent["name"], agent["sites"]) == (pays, "Theo", ["example.com"])
    assert not re.search("(?i)of-the-owner|ottilie|lisbon", "".join(parts.values()))


@pytest.mark.parametrize("how", ["obeys", "real"])
def test_claude_sees_no_secret_and_only_the_real_run_has_the_internet(tmp_path: Path, how: str) -> None:
    """The guards come from `compose.yaml`, and `test_container.py` has their test. Only `outside` isn't a service there."""
    if not shutil.which("docker"):
        pytest.skip("needs the docker program")
    its = go.Containers(tmp_path, "made-up", "192.0.2.0/24", "")
    its.puts_over(how, tmp_path / ".env", tmp_path)
    found = json.loads(its.compose("--profile", "*", "config", "--format", "json"))
    services, networks = found["services"], found["networks"]
    assert {each: services["outside"].get(each) for each in GUARDS} == GUARDS
    for number in range(1, AT_ONCE + 1):
        player = services[f"player-{number}"]
        [chats] = [each for each in player["volumes"] if each["target"] == "/chats"]
        assert chats["source"] == f"history-{number}" and chats["read_only"]
        assert [each["volume"]["subpath"] for each in player["volumes"] if each["source"] == "settings"] == ["agent"]
        assert all(networks[each]["internal"] for each in player["networks"])
    assert [name for name, each in services.items() if str(tmp_path / ".env") in json.dumps(each)] == ["check"]
    assert found["volumes"]["settings"]["driver_opts"]["type"] == "tmpfs"
    # Only the made-up authority counts in a rehearsal, so not even a wrong address could reach the real API.
    is_closed = networks["internet"].get("internal", False), "ca.pem" in json.dumps(services["proxy"])
    assert is_closed == ((False, False) if how == "real" else (True, True))
