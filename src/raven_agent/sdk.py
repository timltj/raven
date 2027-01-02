"""All that Raven sets in the Claude Agent SDK. What isn't here is the SDK's own default.

The SDK starts the engine that is in its package.
"""

import json
import logging
import shutil
from collections.abc import AsyncGenerator, AsyncIterator, Callable, Sequence
from contextlib import aclosing
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any, Protocol, cast
from uuid import uuid4

from claude_agent_sdk import (
    CanUseTool,
    ClaudeAgentOptions,
    ClaudeSDKClient,
    HookContext,
    HookInput,
    HookJSONOutput,
    HookMatcher,
    Message,
    PermissionMode,
    SdkMcpTool,
    create_sdk_mcp_server,
    delete_session,
    query,
)

from raven_agent.preferences import NEVER, models_from, names_of
from raven_agent.prompt import about_raven
from raven_agent.skills import Skills
from raven_agent.storage.attachments import Attachments
from raven_agent.storage.memory import MEMORY
from raven_agent.tools import Current, our_tools
from raven_interface.settings import AgentSettings, Login
from raven_interface.tools import CARD, GET_FILE, GET_STICKERS, SERVER, SHOW_STICKERS
from raven_interface.work import ModelChoice, Settings

# A second model looks at commands and at requests to the network before they run. It works with the login of a plan.
PERMISSION_MODE: PermissionMode = "auto"
# For one message of the engine, in signs. A file that Claude reads is in one, and the 1 MB of the SDK is less than a photo.
LONGEST_MESSAGE = 64 * 1024 * 1024
# In tokens, for the conversation. From 33,000 below it, the engine sums up the older parts. Its own 400,000 is too much here: an
# hour after the last words the prompt cache is gone, and the next answer pays for all of it again.
WINDOW = 150_000
SIDE_STEPS = 6  # How often Claude may go on in a side session, such as after a card that can't be shown.

# The proxy in `docker/envoy.yaml`, the only way out. The first port is Claude, and the second one the web.
CLAUDE, WEB = "http://proxy:8080", "http://proxy:8081"

# They log what they can't read, and that can quote a chat.
for library in ("claude_agent_sdk", "mcp"):
    logging.getLogger(library).setLevel(logging.CRITICAL + 1)


Json = dict[str, Any]


class SideSdk(Protocol):
    """What the side sessions need."""

    def side_options(
        self,
        instructions: str,
        chosen: Settings,
        tools: Sequence[SdkMcpTool[Any]],
        form: Json | None,
        is_over: Callable[[], bool] = lambda: False,
    ) -> ClaudeAgentOptions:
        """Those of a side session. It has these tools and no other one. `form` is the JSON schema of its answer. After a
        tool, the session ends if it `is_over`."""

    def ask(self, content: list[Json], options: ClaudeAgentOptions) -> AsyncGenerator[Message]:
        """One prompt, and all that comes back. No session and no file is left."""


class Sdk(SideSdk, Protocol):
    """What the conversation needs too. The tests have a made-up one."""

    def client(self, session: str, chosen: Settings, current: Current, can_use_tool: CanUseTool) -> ClaudeSDKClient:
        """One that goes on in this session, or starts it if there is none yet. `current` gives the job for our own tools,
        and `can_use_tool` gets the questions for the owner."""

    async def models(self) -> list[ModelChoice]:
        """Those that the owner can choose."""

    def delete(self, session: str) -> None:
        """Delete its file, and what the engine noted beside it. Nothing happens if there is none."""


class RealSideSdk:
    def __init__(self, environment: dict[str, str]) -> None:
        """`environment` has the login and the way to Claude. The SDK adds it to the one of this program."""
        self._environment = environment

    def side_options(
        self,
        instructions: str,
        chosen: Settings,
        tools: Sequence[SdkMcpTool[Any]],
        form: Json | None,
        is_over: Callable[[], bool] = lambda: False,
    ) -> ClaudeAgentOptions:
        """A stranger can start a side session, so it gets nothing that isn't here."""

        async def after_tool(given: HookInput, call: str | None, context: HookContext) -> HookJSONOutput:
            return {"continue_": not is_over()}

        return ClaudeAgentOptions(
            env=self._environment,
            model=chosen.model,
            effort=chosen.effort,
            session_id=str(uuid4()),
            extra_args={"no-session-persistence": None},
            system_prompt=instructions,
            tools=[],  # None of the SDK.
            mcp_servers={SERVER: create_sdk_mcp_server(SERVER, tools=[*tools])} if tools else {},
            strict_mcp_config=True,
            allowed_tools=[f"mcp__{SERVER}__{each.name}" for each in tools],
            permission_mode="dontAsk",  # It refuses every tool that isn't allowed by name.
            max_turns=SIDE_STEPS,
            # Else Claude reads the whole prompt once more after its card, only to say "ok". The end still has the cost.
            hooks={"PostToolUse": [HookMatcher(hooks=[after_tool])]},
            setting_sources=[],
            settings=json.dumps({"autoMemoryEnabled": False}),
            output_format={"type": "json_schema", "schema": form} if form else None,
            verbatim_prompts=True,
            include_partial_messages=True,  # Only these say how much Claude wrote.
            thinking={"type": "adaptive", "display": "summarized"},
            max_buffer_size=LONGEST_MESSAGE,
            stderr=lambda _: None,
        )

    async def ask(self, content: list[Json], options: ClaudeAgentOptions) -> AsyncGenerator[Message]:
        async def prompt() -> AsyncIterator[Json]:
            yield {"type": "user", "message": {"role": "user", "content": content}, "parent_tool_use_id": None}

        # The engine notes calls of our tools in its cache, and an error there can quote the person. So all of its folders are
        # new ones, and go at the end. In the container, they are only in its memory.
        with TemporaryDirectory(ignore_cleanup_errors=True) as folder:
            env = {**options.env, "HOME": folder, "CLAUDE_CONFIG_DIR": folder, "TMPDIR": folder}
            its = replace(options, cwd=folder, env=env)
            async with aclosing(cast(AsyncGenerator[Message], query(prompt=prompt(), options=its))) as messages:
                async for message in messages:
                    yield message


class RealSdk(RealSideSdk):
    def __init__(self, settings: AgentSettings, folder: Path, chats: Path, attachments: Attachments) -> None:
        """`folder` is on the volume, and `CLAUDE_CONFIG_DIR` is its `config`. In `work` is what belongs to Claude: its
        own `CLAUDE.md` and `.claude`, and any file that it makes."""
        self._settings = settings
        self._chats = chats
        self._attachments = attachments
        self._config = folder / "config"
        self._work = folder / "work"
        # Not the same folder: the engine takes the skills in the home folder for those of another account.
        self._home = folder / "home"
        for each in (self._work, self._home):
            each.mkdir(mode=0o700, parents=True, exist_ok=True)
        super().__init__(_through_the_proxy(settings.login, self._home))
        self.skills = Skills(self._work)

    def client(
        self, session: str, chosen: Settings, current: Current, can_use_tool: CanUseTool | None = None
    ) -> ClaudeSDKClient:
        return ClaudeSDKClient(self.options(session, chosen, current, can_use_tool))

    async def models(self) -> list[ModelChoice]:
        """The engine says it at its start. Without a prompt, that costs nothing and leaves no session."""
        async with self.client(str(uuid4()), Settings(), lambda: None) as client:
            info = await client.get_server_info()
        return models_from(info)

    def delete(self, session: str) -> None:
        try:
            delete_session(session, directory=str(self._work))
        except FileNotFoundError:
            pass
        # The engine also notes calls of our tools in its cache, such as one with a wrong field, and those quote people.
        for logs in [*self._home.rglob("mcp-logs-*"), *self._config.rglob("mcp-logs-*")]:
            if logs.is_dir() and not logs.is_symlink():  # Claude can make files here too.
                shutil.rmtree(logs)

    def options(
        self, session: str, chosen: Settings, current: Current, can_use_tool: CanUseTool | None = None
    ) -> ClaudeAgentOptions:
        goes_on = any(self._config.glob(f"projects/*/{session}.jsonl"))
        tools_off = names_of(chosen.tools_off)
        return ClaudeAgentOptions(
            cwd=self._work,
            env=self._environment,
            add_dirs=[self._chats, self._attachments.folder],
            model=chosen.model,
            effort=chosen.effort,
            resume=session if goes_on else None,
            session_id=None if goes_on else session,
            system_prompt={
                "type": "preset",
                "preset": "claude_code",
                "append": about_raven(self._settings, self._chats),
                "snapshot": False,  # Else a session keeps the text it began with, and never hears of a new rule or site.
            },
            mcp_servers={SERVER: our_tools(current, self._attachments)},
            allowed_tools=[
                CARD,
                GET_FILE,
                GET_STICKERS,
                SHOW_STICKERS,
            ],  # They only show something, so no second model has to look at them.
            permission_mode=PERMISSION_MODE,
            setting_sources=["project"],
            skills=self.skills.on(chosen),
            settings=json.dumps(
                {
                    "autoCompactWindow": WINDOW,
                    "autoMemoryDirectory": str(self._work / MEMORY),  # Else the memory is in a folder of the engine.
                    # `skills` counts only for the conversation, and this also for its subagents.
                    "skillOverrides": dict.fromkeys(self.skills.off(chosen), "off"),
                    # Before each page, the engine would ask Anthropic if its site is safe, at an address that the proxy
                    # refuses. The owner's list of sites is there in its place.
                    "skipWebFetchPreflight": True,
                }
            ),
            can_use_tool=can_use_tool,
            disallowed_tools=[*NEVER, *tools_off],
            verbatim_prompts=True,  # Else a "/" at the start is a command, and "@" with a path attaches that file.
            include_partial_messages=True,
            wait_for_background_agents=True,  # What a subagent finds belongs to the answer that started it.
            thinking={"type": "adaptive", "display": "summarized"},  # Else the text of the thinking is empty.
            max_buffer_size=LONGEST_MESSAGE,
            stderr=lambda _: None,  # It can quote a chat, and would be in the log of the container.
        )


def _through_the_proxy(login: Login, home: Path) -> dict[str, str]:
    """The SDK adds these to the ones of the agent itself, where `CLAUDE_CONFIG_DIR` and `TZ` are."""
    # The proxy puts the login of the owner in the place of this one. The engine only has to know which kind it is.
    pays = {"ANTHROPIC_API_KEY" if login == "key" else "CLAUDE_CODE_OAUTH_TOKEN": "placeholder"}
    return {
        **pays,
        # Else the engine asks for five minutes with a key or beyond the limit of a plan. Then the owner pays for each
        # session again and again, and the service refuses the hour of `CacheBreakpoint` in `side_sessions/session.py` after it.
        "CLAUDE_CODE_PROMPT_CACHE_TTL": "1h",
        "ANTHROPIC_BASE_URL": CLAUDE,
        "CLAUDE_CODE_GZIP_REQUEST_BODIES": "0",  # The proxy reads each request, and refuses a compressed one.
        "HTTP_PROXY": WEB,  # Also for the shell of Claude, such as for curl.
        "HTTPS_PROXY": WEB,
        "NO_PROXY": "proxy,localhost,127.0.0.1",
        "HOME": str(home),
        "CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC": "1",
    }
