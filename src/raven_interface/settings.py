"""What the agent gets of `.env`. `raven check` writes it at each start, and the agent reads it. It has no secret: the agent has a
shell, and reads what strangers write."""

from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from pydantic import TypeAdapter

VOLUME = "/settings"  # The Docker volume of `raven check`. Each other container sees only its own folder of it.
OF_THE_AGENT = "agent/settings.json"
Login = Literal["plan", "key"]  # How the owner pays for Claude. Only the proxy has the token or the key itself.


@dataclass(frozen=True)
class AgentSettings:
    login: Login
    name: str
    pronouns: str
    time_zone: str
    sites: tuple[str, ...] = ()  # All that the proxy lets through, beside Claude itself.


def agent_settings(volume: Path = Path(VOLUME)) -> AgentSettings:
    return TypeAdapter(AgentSettings).validate_json((volume / OF_THE_AGENT).read_bytes())
