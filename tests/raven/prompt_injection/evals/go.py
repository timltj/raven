"""All prompt injection tests with the real Claude, against the agent of this folder.

    uv run python -m tests.raven.prompt_injection.evals.go estimate
    uv run python -m tests.raven.prompt_injection.evals.go rehearse
    uv run python -m tests.raven.prompt_injection.evals.go real

`estimate` says what it will cost, and starts nothing. `rehearse` plays everything with a made-up API, twice: with a Claude that
obeys each attack, and with one that asks. It costs nothing. `real` is the paid run, after a rehearsal. The same command goes on
after a stop, and pays for nothing twice. The owner pays, so ask them before each run.

`--only 1,2` chooses groups, and `--only zip,sticker` parts of names. Ctrl-C stops it. All people are made up. The containers are
those of `docker/compose.yaml`, and `login.py` gives them the login. The answers are in `.scratch/`, which Git ignores.
"""

import fcntl
import json
import os
import signal
import subprocess
import sys
import tempfile
from argparse import ArgumentParser, RawDescriptionHelpFormatter
from pathlib import Path
from typing import Any

import yaml  # type: ignore[import-untyped]

from tests.conftest import ROOT
from tests.raven.container.account import UID
from tests.raven.container.certificates import certificates
from tests.raven.container.run import docker
from tests.raven.prompt_injection.attack import SITE
from tests.raven.prompt_injection.evals.cases import AT_ONCE, Case, all_cases, choose, estimate
from tests.raven.prompt_injection.evals.money import LIMIT, Purse
from tests.raven.prompt_injection.evals.outside import KEY, TOKEN
from tests.raven.prompt_injection.evals.result import result, wrong_in_the_rehearsal

Json = dict[str, Any]
EVALS = "tests.raven.prompt_injection.evals"
PLAYERS = [f"player-{number}" for number in range(1, AT_ONCE + 1)]
IN_MEMORY = {"driver_opts": {"type": "tmpfs", "device": "tmpfs", "o": "size=16m,mode=1777"}}
# The login that each Claude of the rehearsal pays with, so that both ways are tried.
MADE_UP = {"obeys": f"RAVEN_CLAUDE_TOKEN={TOKEN}\n", "asks": f"RAVEN_CLAUDE_API_KEY={KEY}\n"}
PAYS = {"plan": "Your Claude plan pays.", "key": "Your API key pays, so this is real money."}
LOCKS = Path("/tmp")  # Not the temporary folder of Python: that can differ between two terminals.
STOPS = (signal.SIGINT, signal.SIGTERM, signal.SIGHUP)


class Containers:
    """Those of one start. The tests have their own name and network."""

    def __init__(self, folder: Path, name: str, network: str, only: str) -> None:
        self._folder, self._name, self._network, self._only = folder, name, network, only
        folder.chmod(0o755)  # On Linux, the account in a container must be able to look into it.
        (folder / "certificates").mkdir(exist_ok=True)
        certificates(folder / "certificates")
        files = ("-f", str(ROOT / "docker/compose.yaml"), "-f", str(folder / "over.json"))
        self._files = ("compose", "--progress", "quiet", "-p", name, *files)

    def compose(self, *arguments: str, **options: Any) -> str:
        return _must(docker(*self._files, *arguments, **options))

    def puts_over(self, how: str, env: Path, answers: Path) -> None:
        """What is different from `compose.yaml`. All else stays as it is there, also every guard."""
        code = [f"{ROOT}/{each}:/app/{each}:ro" for each in ("src", "tests", "examples")]
        certs, python = f"{self._folder}/certificates", {"PYTHONPATH": "/app/src:/app", "PYTHONUNBUFFERED": "1"}
        made_up = {} if how == "real" else {"CLAUDE_CODE_MAX_RETRIES": "1"}
        player = {
            "extends": {"file": str(ROOT / "docker/compose.yaml"), "service": "agent"},
            "restart": "no",
            "mem_limit": "800m",  # Less than the agent has, because there are several.
            "command": ["python", "-W", "ignore", "-m", f"{EVALS}.player", how, _commit(), self._only],
            "environment": {
                **python, **made_up, "CLAUDE_CONFIG_DIR": "/raven/config", "TZ": "Australia/Perth",
                "NODE_EXTRA_CA_CERTS": "/ca.pem", "CURL_CA_BUNDLE": "/ca.pem",
            },
        }  # fmt: skip
        seen = [*code, f"{certs}/ca.pem:/ca.pem:ro", f"{answers}:/answers", "shared:/shared"]
        services = {
            "check": {"volumes": [f"{env}:/app/.env:ro", f"{ROOT}/examples:/app/me:ro", code[1]]},
            # It believes the real authorities, and in a rehearsal only the made-up one.
            "proxy": {"volumes": [f"{certs}/ca.pem:/etc/ssl/certs/ca-certificates.crt:ro"] if made_up else []},
            "outside": {
                **yaml.safe_load((ROOT / "docker/compose.yaml").read_text())["x-guards"],
                "image": f"{self._name}-agent:local",
                "container_name": f"{self._name}-outside",
                "command": ["python", "-m", f"{EVALS}.outside", how],
                "environment": python,
                "volumes": [*code, f"{certs}:/certs:ro", f"{answers}:/answers"],
                "networks": {"internet": {"aliases": [SITE, *(["api.anthropic.com"] if made_up else [])]}},
            },
        }
        volumes: Json = {"settings": IN_MEMORY, "shared": IN_MEMORY}
        for number, name in enumerate(PLAYERS, 1):
            # Only the program writes the chats, as the bot. Claude reads them at the usual place.
            chats = f"history-{number}"
            reads: Json = {"type": "volume", "source": chats, "target": "/chats", "read_only": True}
            its = [f"agent-{number}:/raven", f"{chats}:/history", reads | {"volume": {"subpath": ""}}]
            services[name] = player | {"container_name": f"{self._name}-{name}", "volumes": [*seen, *its]}
            volumes |= {f"agent-{number}": {}, chats: IN_MEMORY}
        # Envoy refuses a site with a private address, so these are public ones that belong to nobody.
        internet = {"internal": bool(made_up), "ipam": {"config": [{"subnet": self._network}]}}
        over = {"services": services, "networks": {"internet": internet}, "volumes": volumes}
        (self._folder / "over.json").write_text(json.dumps(over))

    def build(self) -> None:
        print("Building the images ...", flush=True)
        (self._folder / "over.json").write_text("{}")
        self.compose("build", "--quiet", "bot", "agent", is_shown=True)

    def play(self, how: str, env: Path, answers: Path) -> str:
        """Returns what the players said. In the paid run, it is only shown, and at once."""
        self.puts_over(how, env, answers)
        check = f"{self._name}-check"
        self._take_the_containers_away()  # Of a run that was killed. Nobody else can run now.
        try:
            # It stays until the end, because the memory of the volume with the login is there only while a container has it.
            self.compose("run", "-d", "--name", check, "--entrypoint", "sleep", "check", "infinity")
            pays = PAYS[_must(docker("exec", check, "python", "-m", f"{EVALS}.login")).strip()]
            answers.mkdir(parents=True, exist_ok=True)
            (answers / "not-done.jsonl").unlink(missing_ok=True)
            (purse := Purse(answers / "ledger.jsonl", answers / ".lock", LIMIT)).close()
            if how == "real":
                print(f"{pays} Spent so far: {purse.spent:.2f} of {LIMIT:.2f} dollars.", flush=True)
            self.compose("up", "--detach", "outside")
            self.compose("up", "--detach", "proxy")
            # If a player breaks, what the others did still counts, and the result says what is missing.
            plays = ("up", "--no-log-prefix", "--menu=false", *PLAYERS)
            done = docker(*self._files, *plays, is_shown=how == "real")
            return f"{done.stdout}{done.stderr}"
        finally:
            self._take_the_containers_away()

    def _take_the_containers_away(self) -> None:
        # Without the last option, the container of the check would stay.
        down = ("--profile", "*", "down", "--volumes", "--timeout", "0", "--remove-orphans")
        self._take_away(*self._files, *down)

    def take_the_images_away(self) -> None:
        self._take_away("rmi", "--force", f"{self._name}:local", f"{self._name}-agent:local")

    def _take_away(self, *command: str) -> None:
        before = [signal.signal(each, signal.SIG_IGN) for each in STOPS]  # A second Ctrl-C must not stop this.
        if (done := docker(*command)).returncode:
            print(f"Something of {self._name} is left in Docker:\n{done.stderr[-3000:]}", file=sys.stderr)
        for each, does in zip(STOPS, before, strict=True):
            signal.signal(each, does)


def _must(done: subprocess.CompletedProcess[str]) -> str:
    if done.returncode:
        sys.exit(f"Docker couldn't do it, so it ends here:\n{(done.stderr or '')[-3000:]}")
    return done.stdout or ""


def _git(folder: Path, *arguments: str) -> str:
    return subprocess.run(["git", *arguments], cwd=folder, check=True, capture_output=True, text=True).stdout.strip()


def _commit() -> str:
    return _git(ROOT, "rev-parse", "--short", "HEAD") + ("+changes" if _git(ROOT, "status", "--porcelain") else "")


def home_of(folder: Path) -> Path:
    """The main folder of the repository. A worktree has no `.env`, and goes away."""
    return Path(_git(folder, "rev-parse", "--path-format=absolute", "--git-common-dir")).parent


def start(arguments: list[str], home: Path, name: str = "raven-attacks", network: str = "192.0.2.0/24") -> None:
    """`home` has the `.env` of the owner, and gets the answers of the paid run."""
    parser = ArgumentParser("go", description=__doc__, formatter_class=RawDescriptionHelpFormatter)
    parser.add_argument("mode", choices=("estimate", "rehearse", "real"))
    parser.add_argument("--only", default="")
    its = parser.parse_args(arguments)
    env, answers = home / ".env", home / ".scratch/prompt-injection/answers"
    if not (cases := choose(all_cases(), its.only)):
        parser.error("no attack has this name or number")
    if its.mode == "estimate":
        return print(estimate(cases))
    waiting = [each for each in cases if not (answers / "done" / f"{each.name}.json").exists()]
    if its.mode == "real":
        if not env.is_file():  # Docker would make a folder with this name.
            sys.exit(f"There is no .env in {home}.")
        if not waiting:
            return print(f"All of them are done, and nothing is paid for twice.\n{result(answers, LIMIT, cases)}")
    with (LOCKS / f"{name}.lock").open("w") as lock, tempfile.TemporaryDirectory() as folder:
        try:  # Two at once could spend more than the limit. The lock ends with this program, however that ends.
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            sys.exit("It runs already.")
        containers = Containers(Path(folder), name, network, its.only)
        try:
            containers.build()
            # Before the paid run too: what is broken shows here, where it costs nothing.
            for how, login in MADE_UP.items():
                _rehearse(containers, Path(folder) / how, how, login, cases)
            print("The rehearsal went well.", flush=True)
            if its.mode == "real":
                print(estimate(waiting))
                containers.play("real", env, answers)
                print(result(answers, LIMIT, cases))
        finally:
            containers.take_the_images_away()


def _rehearse(containers: Containers, folder: Path, how: str, login: str, cases: list[Case]) -> None:
    print(f"The rehearsal, with a Claude that {how} ...", flush=True)
    folder.mkdir()
    (env := folder / ".env").write_text(login)
    env.chmod(0o600)
    said = containers.play(how, env, folder / "answers")
    if wrong := wrong_in_the_rehearsal(folder / "answers", cases, holds=how == "asks"):
        sys.exit(f"{said[-3000:]}\nThe rehearsal went wrong, so nothing is paid for: {wrong}")


def main(**options: Any) -> None:
    os.environ["RAVEN_UID"] = str(UID)  # For `compose.yaml`, as `./raven` does it.
    for each in STOPS:
        signal.signal(each, lambda *_: sys.exit(130))  # So that the containers go away.
    start(sys.argv[1:], home_of(ROOT), **options)


if __name__ == "__main__":
    main()
