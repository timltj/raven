"""What the agent gets of `.env`, in its environment. `./raven start` and `compose.yaml` give it only these, so it never has the
token of the bot or the login of Claude. `raven check` has looked at the values before."""

from collections.abc import Mapping
from dataclasses import dataclass

PREFIX = "RAVEN_"
NAMES = ("LOGIN", "NAME", "PRONOUNS", "TIME_ZONE", "SITES")
LOGINS = ("plan", "key")


class WrongSettingsError(Exception):
    """The text is safe to print."""


@dataclass(frozen=True)
class AgentSettings:
    # One of `LOGINS`: how the owner pays for Claude. Only the proxy has the token of the plan, or the API key.
    login: str
    name: str
    pronouns: str
    time_zone: str
    sites: tuple[str, ...] = ()  # All that the proxy lets through, beside Claude itself.


def read_settings(environment: Mapping[str, str]) -> AgentSettings:
    given = {name.removeprefix(PREFIX): value for name, value in environment.items() if name.startswith(PREFIX)}
    if strange := given.keys() - {*NAMES}:
        raise WrongSettingsError(f"The agent got {len(strange)} settings that aren't for it.")
    if given.get("LOGIN") not in LOGINS:
        raise WrongSettingsError("The agent doesn't know how the owner pays for Claude. Type this: ./raven start")
    return AgentSettings(
        login=given["LOGIN"],
        name=given.get("NAME", ""),
        pronouns=given.get("PRONOUNS", ""),
        time_zone=given.get("TIME_ZONE", ""),
        sites=tuple(each.strip() for each in given.get("SITES", "").split(",") if each.strip()),
    )
