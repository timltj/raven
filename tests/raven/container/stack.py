"""The bot, the agent and the proxy in the containers of `compose.yaml`, with the real Agent SDK and its real engine. Only
Telegram, the Claude API, the sites and the people are made up, and nothing here can reach the internet."""

import json
import subprocess
from pathlib import Path
from typing import Any
from uuid import uuid4

from tests.conftest import ROOT
from tests.raven.container.behind_proxy import BehindProxy
from tests.raven.container.inside_agent_api import to_try
from tests.raven.container.run import docker

Json = dict[str, Any]
MIRA, OWEN, NOOR = 2001, 2002, 2003
OUR_SKILLS = ("choosing-stickers", "drafting", "keeping-memory", "looking-at-attachments")
OF_THE_BOT, OF_CLAUDE = "12:MADE-UP-OF-THE-BOT", "MADE-UP-TOKEN"
SETTINGS = f"""RAVEN_TELEGRAM_TOKEN={OF_THE_BOT}
RAVEN_CLAUDE_TOKEN={OF_CLAUDE}
RAVEN_NAME=Theo
RAVEN_PRONOUNS=he/him
RAVEN_TIME_ZONE=Australia/Perth
"""
# Other names, made-up settings, and a Claude API of our own. All else stays as in `compose.yaml`.
OTHERWISE = """
name: {name}
services:
  bot:
    image: {name}:test
    container_name: {name}
    command: [sleep, infinity]
    volumes: ["{for_the_bot}:/app/.env:ro", "{folder}/me:/app/me:ro", "{root}/tests:/made-up/tests:ro"]
    environment: {{PYTHONPATH: "/app/src:/made-up"}}
  agent:
    image: {name}-agent:test
    container_name: {name}-agent
    volumes: ["{certificates}/ca.pem:/ca.pem:ro"]
    environment: {{CLAUDE_CODE_MAX_RETRIES: "1", NODE_EXTRA_CA_CERTS: /ca.pem, CURL_CA_BUNDLE: /ca.pem}}
{proxy}
networks:
{network}
volumes:
  data: {{name: {name}-data}}
  agent: {{name: {name}-agent}}
"""

# The engine as in the conversation, but without the safety check of the mode "auto": that comes from the real API with each
# answer, and nobody describes its form. Prints what Claude said and what the engine did.
ENGINE = """
import asyncio, json, os, sys
from dataclasses import replace
from pathlib import Path
from uuid import uuid4
from claude_agent_sdk import ClaudeSDKClient
from raven_agent.storage.attachments import Attachments
from raven_agent.sdk import RealSdk
from raven_agent.settings import read_settings
from raven_interface.work import Settings

async def main():
    folder = Path("/tmp/engine")
    (folder / "config").mkdir(parents=True, exist_ok=True)
    os.environ["CLAUDE_CONFIG_DIR"] = str(folder / "config")
    sdk = RealSdk(read_settings(os.environ), folder, Path("/chats"), Attachments(folder / "files"))
    options = sdk.options(str(uuid4()), Settings(), lambda: None)
    options = replace(options, permission_mode="bypassPermissions", verbatim_prompts=False)
    async with ClaudeSDKClient(options) as client:
        for words in json.loads(sys.argv[1]):
            await client.query(words)
            async for message in client.receive_response():
                print(getattr(message, "subtype", ""), getattr(message, "result", ""))

asyncio.run(main())
"""
# In the container of the bot: until the agent answers. A page of the settings doesn't wait for it, but says that it is away.
ANSWERS = """
import time
from raven.agent.client import AgentAwayError, AgentClient

end = time.monotonic() + 60
while True:
    try:
        AgentClient().choices()
        break
    except AgentAwayError:
        if time.monotonic() > end:
            raise
        time.sleep(0.2)
"""


class Stack:
    def __init__(self, folder: Path, network: str) -> None:
        self.name = f"raven-test-03-{uuid4().hex[:8]}"
        self.agent = f"{self.name}-agent"
        its = BehindProxy(folder, self.name, network)
        its.start(SETTINGS)
        self._environment = its.environment
        (folder / "me").mkdir()
        for name in ("voice", "facts"):
            (folder / f"me/{name}.md").write_text(f"<!-- MARK-NOTE -->\nMARK-{name.upper()}\n")
        self._otherwise = folder / "otherwise.yaml"
        files = {"folder": folder, "root": ROOT, "certificates": its.certificates, "for_the_bot": its.for_the_bot}
        self._otherwise.write_text(OTHERWISE.format(name=self.name, proxy=its.services, network=its.network, **files))

    def compose(self, *arguments: str) -> str:
        files = ("-f", str(ROOT / "docker/compose.yaml"), "-f", str(self._otherwise))
        done = docker("compose", "-p", self.name, *files, *arguments, environment=self._environment)
        assert done.returncode == 0, done.stderr[-3000:]
        return done.stdout

    def start(self) -> None:
        self.compose("run", "--rm", "--no-deps", "-T", "bot", "mkdir", "-p", "/app/data/history")  # As `raven check`.
        self.compose("up", "--detach", "api")
        self.compose("up", "--detach", "--force-recreate", "bot", "agent", "proxy")
        # The engine tries only once more here, so the proxy must know the address of the API already.
        ask = "curl -sf --json {} proxy:8080/v1/messages/count_tokens"
        assert self.shell(f"timeout 60 sh -c 'until {ask}; do sleep 1; done'").returncode == 0
        self._wait_for_the_agent()

    def _wait_for_the_agent(self) -> None:
        done = docker("exec", self.name, "python", "-c", ANSWERS)
        assert done.returncode == 0, done.stderr[-3000:]

    def bot(self, *steps: tuple[Any, ...]) -> list[str]:
        """A start of the bot, and all that the owner saw until its end."""
        program = ("python", "-m", "tests.raven.container.inside_agent_bot", json.dumps(steps))
        done = docker("exec", self.name, *program)
        assert done.returncode == 0, done.stderr[-3000:]
        report = json.loads(done.stdout)
        told: list[str] = report["told"]
        self.traces: list[Json] = report["traces"]
        self.log: list[str] = report["log"]
        return told

    def types(self, text: str) -> Json:
        """What the API says about the request that came of it."""
        [answer] = self.bot(("types", text), ("waits", 1))
        said: Json = json.loads(answer)
        return said

    def tries(self, tool: str, **arguments: Any) -> str:
        """Claude calls this tool. Returns what came back."""
        [answer] = self.bot(("types", to_try(tool, arguments)), ("waits", 1))
        return answer

    def engine(self, *words: str) -> str:
        """What the engine says when the owner types these."""
        done = docker("exec", self.agent, "python", "-c", ENGINE, json.dumps(words))
        assert done.returncode == 0, done.stderr[-3000:]
        return done.stdout

    def shell(self, command: str) -> subprocess.CompletedProcess[str]:
        """With the rights of the agent, as Claude's own shell, but nobody looks at the command before."""
        return docker("exec", self.agent, "sh", "-c", command)
