"""Runs in the container of the check: it gives the login of an `.env` to the proxy, as `raven check` does. All other settings
are made up, so Claude and the proxy get nothing else of the owner. Prints who pays, `plan` or `key`."""

import sys
from pathlib import Path

from raven.cli import ENVOY, PARTS, SETTINGS
from raven.core.storage import write_whole
from raven.settings import WrongSettingsError, files_of, settings_from, text_of
from raven_interface.settings import agent_settings
from tests.raven.prompt_injection.attack import SITE

MADE_UP = f"""
RAVEN_TELEGRAM_TOKEN=12:MADE-UP
RAVEN_NAME=Theo
RAVEN_PRONOUNS=he/him
RAVEN_TIME_ZONE=Australia/Perth
RAVEN_SITES={SITE}
"""


def files(env: Path) -> dict[str, str]:
    login = [line for line in text_of(env).splitlines() if "RAVEN_CLAUDE" in line.partition("=")[0]]
    settings_from(text := "\n".join(login) + MADE_UP)
    return files_of(text, ENVOY.read_text(encoding="utf-8"))


if __name__ == "__main__":
    try:
        for name, its in files(SETTINGS).items():
            write_whole(PARTS / name, its)
    except WrongSettingsError as error:
        sys.exit(str(error))
    print(agent_settings().login)
