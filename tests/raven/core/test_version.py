"""An app that is older than the data doesn't touch it, and says why."""

from pathlib import Path

import pytest

from raven import cli


@pytest.fixture
def runs(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> list[Path]:
    """The data folders on which the app has started."""
    started: list[Path] = []
    env = tmp_path / ".env"
    env.write_text("RAVEN_TELEGRAM_TOKEN=12:MADE-UP\nRAVEN_NAME=Theo\nRAVEN_PRONOUNS=he/him\nRAVEN_TIME_ZONE=UTC\n")
    env.chmod(0o600)
    (tmp_path / "data/shared").mkdir(parents=True)
    monkeypatch.setattr(cli, "ROOT", tmp_path)
    monkeypatch.setattr(cli, "SETTINGS", env)
    monkeypatch.setattr(cli, "run", lambda settings, data: started.append(data))
    return started


def start(monkeypatch: pytest.MonkeyPatch, *words: str) -> str:
    """What it says if it doesn't start."""
    monkeypatch.setattr("sys.argv", ["raven", *words])
    if words:  # `./raven` lets the check see the whole `.env`, and gives the bot only its part.
        cli.SETTINGS.write_text(f"{cli.SETTINGS.read_text()}RAVEN_CLAUDE_TOKEN=MADE-UP\n")
    try:
        cli.main()
    except SystemExit as stopped:
        return str(stopped)
    return ""


def test_data_gets_the_number_of_the_app_that_starts_on_it(
    runs: list[Path], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    version = tmp_path / "data/version"
    assert start(monkeypatch) == "" and version.read_text() == "9\n"
    assert start(monkeypatch) == "" and len(runs) == 2


def test_the_check_changes_nothing(runs: list[Path], tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    assert start(monkeypatch, "check") == "" and runs == [] and not (tmp_path / "data/version").exists()


@pytest.mark.parametrize(("written", "said"), [("10\n", "newer"), ("999\n", "newer"), ("not whole\n", "restore")])
@pytest.mark.parametrize("words", [(), ("check",)])
def test_it_does_not_start_on_newer_or_half_restored_data(
    runs: list[Path], tmp_path: Path, monkeypatch: pytest.MonkeyPatch, written: str, said: str, words: tuple[str, ...]
) -> None:
    version = tmp_path / "data/version"
    version.write_text(written)
    assert said in start(monkeypatch, *words)
    assert runs == [] and version.read_text() == written
