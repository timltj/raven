"""An `.env` goes into `raven check`, and the part of each container comes out."""

from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest
import yaml  # type: ignore[import-untyped]

from raven import cli
from raven.settings import SETTINGS, Setting, settings_from
from raven_interface.settings import AgentSettings, Login, agent_settings

LOGIN = "RAVEN_CLAUDE_TOKEN=MADE-UP-TOO\n"
ENV = (
    f"RAVEN_TELEGRAM_TOKEN=12:MADE-UP\n{LOGIN}RAVEN_NAME=Theo\nRAVEN_PRONOUNS=he/him\nRAVEN_TIME_ZONE=Australia/Perth\n"
)


class Check:
    def __init__(self, folder: Path, patch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
        self._env, self.parts, self._capsys = folder / ".env", folder / "settings", capsys
        (folder / "data/shared").mkdir(parents=True)  # As after the first start, so it needs no `me/`.
        for name, value in (("ROOT", folder), ("SETTINGS", self._env), ("PARTS", self.parts)):
            patch.setattr(cli, name, value)
        patch.setattr("sys.argv", ["raven", "check"])

    def __call__(self, env: str) -> str:
        """All that it prints."""
        self._env.write_text(env, encoding="utf-8", newline="")
        self._env.chmod(0o600)
        cli.main()
        said = self._capsys.readouterr()
        return said.out + said.err

    def files(self) -> dict[str, str]:
        found = [path for path in self.parts.rglob("*") if path.is_file()]
        assert {path.stat().st_mode & 0o777 for path in found} <= {0o600}
        return {str(path.relative_to(self.parts)): path.read_text(encoding="utf-8") for path in found}


@pytest.fixture
def check(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> Check:
    return Check(tmp_path, monkeypatch, capsys)


def _find(settings: Any, name: str) -> list[Any]:
    """All values with this name, however deep."""
    if isinstance(settings, dict):
        here = [settings[name]] if name in settings else []
        return here + [each for value in settings.values() for each in _find(value, name)]
    return [each for value in settings for each in _find(value, name)] if isinstance(settings, list) else []


@pytest.mark.parametrize(
    ("line", "login", "header", "kind"),
    [
        (LOGIN, "Bearer MADE-UP-TOO", "authorization", "plan"),
        # With what comes along when somebody pastes it: a no-break space, and the line end of Windows.
        ("RAVEN_CLAUDE_TOKEN=\u00a0MADE-UP-TOO\u00a0\r\n", "Bearer MADE-UP-TOO", "authorization", "plan"),
        (" RAVEN_CLAUDE_API_KEY = MADE-UP-TOO \r\n", "MADE-UP-TOO", "x-api-key", "key"),
    ],
)
def test_each_container_gets_only_what_it_needs_of_the_settings(
    check: Check, line: str, login: str, header: str, kind: Login
) -> None:
    """Only the proxy gets the login of Claude, only the bot gets the token of Telegram, and the agent gets neither."""
    name = "Zoë-Lucía O'Neill Зоя"
    text = ENV.replace(LOGIN, line).replace("RAVEN_NAME=Theo", f"  RAVEN_NAME = {name}\r")
    text += "RAVEN_QUIET_SECONDS=9\n RAVEN_MESSAGES_KEPT = 50 \r\nRAVEN_DIGEST=off\nRAVEN_NIGHT=22-7\nRAVEN_LOG=INFO\n"
    text += " RAVEN_TRACES = OFF \r\n RAVEN_SITES = example.org, *.example.com \r\n"
    assert check(text) == "off\n"
    files = check.files()
    assert files.keys() == {"bot/settings.env", "agent/settings.json", "proxy/login", "proxy/envoy.yaml"}
    assert [each for each, its in files.items() if "MADE-UP-TOO" in its] == ["proxy/login"]
    assert [each for each, its in files.items() if "12:MADE-UP" in its] == ["bot/settings.env"]

    whole = settings_from(text)
    assert settings_from(files["bot/settings.env"], "bot") == replace(whole, claude_token="", claude_api_key="")
    assert whole.name == name and not whole.traces

    assert files["proxy/login"] == login
    proxy = yaml.safe_load(files["proxy/envoy.yaml"])
    assert _find(proxy, "header") == [header]
    assert _find(proxy, "domains") == [["*"], ["example.org:443"], ["*.example.com:443"], ["*"]]
    [_, *listed, refused] = [each for its in _find(proxy, "virtual_hosts") for each in its]
    # The log has only this name, so it must be the one that the owner wrote.
    assert [each["name"] for its in listed for each in its["routes"]] == ["example.org", "*.example.com"]
    assert {each["name"] for each in refused["routes"]} == {"refused"}

    assert agent_settings(check.parts) == AgentSettings(
        kind, name, "he/him", "Australia/Perth", ("example.org", "*.example.com")
    )


def test_what_the_owner_left_out_has_its_default_and_no_site_is_open(check: Check) -> None:
    assert check(ENV) == "on\n"
    files = check.files()
    assert settings_from(files["bot/settings.env"], "bot") == replace(settings_from(ENV), claude_token="")
    assert _find(yaml.safe_load(files["proxy/envoy.yaml"]), "domains") == [["*"], ["none.invalid:443"], ["*"]]
    assert agent_settings(check.parts).sites == ()


def test_a_new_setting_goes_to_nobody_until_it_says_to_whom(check: Check, monkeypatch: pytest.MonkeyPatch) -> None:
    new = Setting("NEW", "", SETTINGS[0].values, "A made-up one.")
    monkeypatch.setattr("raven.settings.SETTINGS", (*SETTINGS, new))
    check(f"{ENV}RAVEN_NEW=34:MADE-UP-NEW\n")
    assert "12:MADE-UP" in str(check.files()) and "NEW" not in str(check.files())
    # The agent can't get one that it doesn't know, and that is no silent mistake.
    monkeypatch.setattr("raven.settings.SETTINGS", (*SETTINGS, replace(new, goes_to=("agent",))))
    with pytest.raises(TypeError, match="new"):
        check(f"{ENV}RAVEN_NEW=34:MADE-UP-NEW\n")


@pytest.mark.parametrize("wrong", ["RAVEN_DIGEST=99\n", "RAVEN_TRACES=of\n", "RAVEN_GONE=x\n"])
def test_a_wrong_setting_is_named_and_changes_nothing(
    check: Check, capsys: pytest.CaptureFixture[str], wrong: str
) -> None:
    check(ENV)
    before = check.files()
    with pytest.raises(SystemExit) as error:
        check(ENV.replace("Theo", "Owen") + wrong)
    assert wrong.partition("=")[0] in str(error.value) and "MADE-UP" not in str(error.value)
    assert check.files() == before and capsys.readouterr() == ("", "")  # `./raven` hears no answer.
