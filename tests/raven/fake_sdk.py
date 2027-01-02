"""A made-up Agent SDK: the owner's words go in as prompts, and real messages of the SDK come out. It stands in for
`RealSdk` in `raven_agent/sdk.py`."""

import asyncio
import json
from collections.abc import AsyncGenerator, AsyncIterator, Callable, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from claude_agent_sdk import (
    AssistantMessage,
    CanUseTool,
    ClaudeAgentOptions,
    Message,
    ResultMessage,
    SdkMcpTool,
    StreamEvent,
    SystemMessage,
    TextBlock,
    ThinkingBlock,
    ToolPermissionContext,
    ToolResultBlock,
    ToolUseBlock,
    UserMessage,
    create_sdk_mcp_server,
)
from mcp import Client

from raven_agent.preferences import models_from
from raven_agent.storage.attachments import Attachments
from raven_agent.tools import Current, our_tools
from raven_interface.tools import SERVER
from raven_interface.work import ModelChoice, Settings

Json = dict[str, Any]
COST = 0.01  # Of each turn. The SDK adds them up over the whole session.
USAGE = {"input_tokens": 1000, "output_tokens": 10}  # Of each message in a side session.
MODEL = "made up"
EFFORTS = ["low", "medium", "high", "xhigh", "max"]
# As the engine says it. Only the last one is made up. It has no mode "auto".
MODELS: list[Json] = [
    {"value": "default", "resolvedModel": "claude-sonnet-5-6", "displayName": "Default (recommended)"},
    {"value": "sonnet", "resolvedModel": "claude-sonnet-5-6", "displayName": "Sonnet", "description": "Sonnet 5.6"},
    {"value": "opus", "resolvedModel": "claude-opus-5-6", "displayName": "Opus", "description": "Opus 5.6"},
    {"value": "fable", "resolvedModel": "claude-fable-5-2", "displayName": "Fable", "description": "Fable 5.2"},
    {"value": "old", "resolvedModel": "claude-old-1", "displayName": "Old", "description": "Old 1"},
]
for each in MODELS[:4]:
    each |= {"supportsAutoMode": True, "supportedEffortLevels": EFFORTS}


@dataclass
class Call:
    """Claude calls a tool, and this comes back. In `within`, a subagent of the call with this number does it."""

    tool: str
    given: Json
    result: Any = "PRIVATE"
    failed: bool = False
    within: int | None = None


class Dies(Exception):
    """In place of an answer: the engine ends in the middle."""


@dataclass
class Uses:
    """A call of one of our own tools, in place of a text. A function gives its input at the moment of the call."""

    tool: str
    given: Callable[[], Json]


def drafts(*parts: str | tuple[str, int], **fields: Any) -> Uses:
    """A side session shows this card. A part is a text, or a text and the number of the message that it replies to. A field can
    be a function, for what the session knows only then."""
    its = [(each, 0) if isinstance(each, str) else each for each in parts]
    given = {"shows": "draft", "parts": [{"text": text, "reply_to": to} for text, to in its]}
    return Uses("card", lambda: given | {name: its() if callable(its) else its for name, its in fields.items()})


@dataclass
class Asks:
    """In place of an answer: Claude calls a tool that needs somebody's yes, and then says this."""

    tool: str
    given: Json
    then: str = "ok"


@dataclass
class Ends:
    """The end of a side session has these fields."""

    fields: Json


def data_of(prompt: list[Json]) -> Json:
    """What the prompt of a side session says. For a card, that is a line for each message of the chat, and then the rest."""
    found: list[Json] = [json.loads(each["text"]) for each in prompt if each.get("text", "").startswith("{")]
    return {"messages": found[:-1]} | (found[-1] if found else {})


@dataclass
class Side:
    """One side session."""

    content: list[Json]
    options: ClaudeAgentOptions
    heard: list[str] = field(default_factory=list)  # What our own tools said.
    goes_on: bool = True

    @property
    def data(self) -> Json:
        return data_of(self.content)

    @property
    def instructions(self) -> str:
        return str(self.options.system_prompt)

    @property
    def text(self) -> str:
        return "\n".join(each["text"] for each in self.content if each["type"] == "text")


def asks(*questions: tuple[str, list[str]], several: bool = False, then: str = "ok") -> Asks:
    """Claude asks the owner. Each question has its choices."""
    given = [
        {
            "question": text,
            "header": "Made up",
            "options": [{"label": each, "description": f"about {each}"} for each in choices],
            "multiSelect": several,
        }
        for text, choices in questions
    ]
    return Asks("AskUserQuestion", {"questions": given}, then)


async def _use(server: Any, tool: str, given: Json) -> str:
    async with Client(server) as client:
        [said] = (await client.call_tool(tool, given)).content
    assert said.type == "text"
    return said.text


class FakeSdk:
    """It gives the results from `will` in order, and else "answer 1", "answer 2" and so on. After `hold`, an answer has begun
    and ends only after `release`, or when somebody interrupts it."""

    def __init__(self) -> None:
        self.sessions: dict[str, list[str]] = {}  # The files: all prompts that each session knows.
        self.prompts: list[str] = []
        self.clients: list[FakeClient] = []
        # A text, several texts with `Call` and `Uses` between them, `Asks`, fields of the end, or an error.
        self.results: list[Any] = []
        self.heard: list[str] = []  # What our own tools said.
        self.costs: dict[str, float] = {}
        self.count = 0
        self.holds = False
        self.is_held = False
        self.go_on = asyncio.Event()
        self.attachments: Attachments  # Those of the agent.
        self.takes_in = False  # What comes during an answer gets the same one. Else it gets its own.
        self.ignores_interrupts = False
        self.permissions: list[Any] = []  # What came back for each `Asks`.
        self.ends_with: Json = {}  # Fields of the end of each answer, whatever it says.
        self.sides: list[Side] = []  # All side sessions.
        self.side_results: list[list[Any]] = []
        # What a side session for a card does if `side_will` said nothing. See `fake_claude.py`.
        self.answers_with: Callable[[Side], Any] = lambda side: None
        self.learns_with: Callable[[Side], Any] = lambda side: None  # The same for one that learns.
        self.looks_with: Callable[[Side], Any] = lambda side: None  # And for one that looks at stickers.
        # What the conversation does with a prompt if `will` said nothing.
        self.talks_with: Callable[[str], Any] = lambda prompt: None
        self.holds_sides = False
        self.sides_go_on = asyncio.Event()
        self.sides_at_once = 0  # The most that there ever were.
        self._is_over: dict[str | None, Callable[[], bool]] = {}  # By the id of the side session.

    def will(self, *results: Any) -> None:
        self.results += results

    def side_will(self, *results: Any) -> None:
        """What the next side session does, one after the other. See `ask`."""
        self.side_results.append([*results])

    # --- what the conversation calls ---

    def client(self, session: str, chosen: Settings, current: Current, can_use_tool: CanUseTool) -> Any:
        client = FakeClient(self, session, chosen, current, can_use_tool)
        self.clients.append(client)
        return client

    # --- what the side sessions call ---

    def side_options(
        self,
        instructions: str,
        chosen: Settings,
        tools: Sequence[SdkMcpTool[Any]],
        form: Json | None,
        is_over: Callable[[], bool] = lambda: False,
    ) -> ClaudeAgentOptions:
        self._is_over[session := f"side {len(self.sides) + 1}"] = is_over
        return ClaudeAgentOptions(
            system_prompt=instructions,
            model=chosen.model,
            effort=chosen.effort,
            session_id=session,
            mcp_servers={SERVER: create_sdk_mcp_server(SERVER, tools=[*tools])},
            allowed_tools=[each.name for each in tools],
            output_format={"type": "json_schema", "schema": form} if form else None,
        )

    async def ask(self, content: list[Json], options: ClaudeAgentOptions) -> AsyncGenerator[Message]:
        """It does what `side_will` says: a text, `Uses`, an object for the form, fields of the end in `Ends`, or an error. Else it
        shows a card with "draft 1" and so on, if it can, or learns nothing."""
        self.sides.append(Side(content, options))
        self.sides_at_once = max(self.sides_at_once, sum(each.goes_on for each in self.sides))
        side = self.sides[-1]
        servers: Any = options.mcp_servers
        results: list[Any] = ["ok"]
        if self.side_results:
            results = self.side_results.pop(0)
        elif "card" in options.allowed_tools:
            results = [self.answers_with(side) or drafts(f"draft {len(self.sides)}"), "ok"]
        elif options.output_format and "gone" in options.output_format["schema"]["properties"]:
            results = [self.learns_with(side) or {"memory": json.loads(side.text)["memory"], "gone": []}]
        elif options.output_format and (looked := self.looks_with(side)):
            results = [looked]
        its: Json = {"subtype": "success", "is_error": False, "total_cost_usd": COST}
        try:
            if self.holds_sides:
                await self.sides_go_on.wait()
            for number, result in enumerate(results):
                if isinstance(result, BaseException):
                    raise result
                if isinstance(result, Ends):
                    its |= result.fields
                elif isinstance(result, dict):
                    its["structured_output"] = result
                elif isinstance(result, Uses):
                    call, name, given = f"toolu_{number}", f"mcp__{SERVER}__{result.tool}", result.given()
                    yield AssistantMessage([ToolUseBlock(call, name, given)], MODEL, usage=USAGE)
                    side.heard.append(await _use(servers[SERVER]["instance"], result.tool, given))
                    yield UserMessage([ToolResultBlock(call, [{"type": "text", "text": side.heard[-1]}])])
                    if self._is_over[options.session_id]():
                        break
                else:
                    yield AssistantMessage([TextBlock(result)], MODEL, usage=USAGE)
            yield ResultMessage(duration_ms=1, duration_api_ms=1, num_turns=2, session_id="made up", **its)
            if its["is_error"]:
                raise RuntimeError("PRIVATE")  # As the SDK does it.
        finally:
            side.goes_on = False

    async def models(self) -> list[ModelChoice]:
        return models_from({"models": MODELS})

    def delete(self, session: str) -> None:
        self.sessions.pop(session, None)


class FakeClient:
    def __init__(
        self, sdk: FakeSdk, session: str, chosen: Settings, current: Current, can_use_tool: CanUseTool
    ) -> None:
        self._sdk = sdk
        self._tools = our_tools(current, sdk.attachments)["instance"]
        self._can_use_tool = can_use_tool
        self.chosen = chosen
        self.model = chosen.model
        self.session = session
        its: Any = {"type": "preset", "preset": "claude_code", "append": "RULES"}
        self.options = ClaudeAgentOptions(system_prompt=its, effort="medium", add_dirs=[Path("/chats")])
        self.goes_on = session in sdk.sessions
        self.is_connected = False
        self._asked: list[str] = []  # The ids of the prompts without a result.
        self._interrupted = asyncio.Event()

    async def connect(self) -> None:
        self.is_connected = True

    async def disconnect(self) -> None:
        self.is_connected = False

    async def set_model(self, model: str) -> None:
        assert self.is_connected
        self.model = model

    async def interrupt(self) -> None:
        if not self._sdk.ignores_interrupts:
            self._interrupted.set()

    async def query(self, prompt: AsyncIterator[Json]) -> None:
        assert self.is_connected
        async for message in prompt:
            text = message["message"]["content"]
            self._sdk.sessions.setdefault(self.session, []).append(text)
            self._sdk.prompts.append(text)
            self._asked.append(message["uuid"])

    async def receive_response(self) -> AsyncIterator[Message]:
        sdk = self._sdk
        sdk.count += 1
        result = sdk.results.pop(0) if sdk.results else sdk.talks_with(sdk.sessions[self.session][-1])
        result = f"answer {sdk.count}" if result is None else result
        self._interrupted.clear()
        yield SystemMessage("init", {})
        yield SystemMessage("a kind that is new", {})
        yield self._event({"type": "content_block_start", "content_block": {"type": "thinking"}})
        yield self._event({"type": "content_block_delta", "delta": {"type": "thinking_delta", "thinking": "Hm."}})
        yield AssistantMessage([ThinkingBlock("Hm.", "made up")], MODEL)
        if isinstance(result, BaseException):
            raise result
        if isinstance(result, Asks):
            yield AssistantMessage([ToolUseBlock("toolu_asks", result.tool, result.given)], MODEL)
            if (permission := await self._permission(result)) is None:
                yield self._result(1, is_error=True, subtype="error_during_execution")
                return
            sdk.permissions.append(permission)
            yield UserMessage([ToolResultBlock("toolu_asks", "The answer is here.")])
            result = result.then
        fields = result if isinstance(result, dict) else {}
        texts = [] if fields else [result] if isinstance(result, str) else result
        for number, text in enumerate(texts):
            if isinstance(text, Uses):
                its, name, given = f"toolu_{number}", f"mcp__raven__{text.tool}", text.given()
                yield AssistantMessage([ToolUseBlock(its, name, given)], MODEL)
                sdk.heard.append(await _use(self._tools, text.tool, given))
                said: list[Json] = [{"type": "text", "text": sdk.heard[-1]}]
                yield UserMessage([ToolResultBlock(its, said)])
                continue
            if isinstance(text, Call):
                its, within = f"toolu_{number}", None if text.within is None else f"toolu_{text.within}"
                yield AssistantMessage([ToolUseBlock(its, text.tool, text.given)], MODEL, within)
                yield UserMessage([ToolResultBlock(its, text.result, text.failed)], parent_tool_use_id=within)
                continue
            yield self._event({"type": "content_block_start", "content_block": {"type": "text", "text": ""}})
            for piece in (text[:3], text[3:]):
                yield self._event({"type": "content_block_delta", "delta": {"type": "text_delta", "text": piece}})
            if sdk.holds and await self._is_interrupted():
                yield self._result(1, is_error=True, subtype="error_during_execution")
                return
            yield AssistantMessage([TextBlock(text)], MODEL)
            yield AssistantMessage([TextBlock("A thought of a subagent.")], MODEL, parent_tool_use_id="toolu_1")
        if fields.get("result"):  # The engine shows its own words about an error as an answer too.
            yield AssistantMessage([TextBlock(fields["result"])], MODEL, error="unknown")
        yield self._result(len(self._asked) if sdk.takes_in else 1, **fields)

    async def _permission(self, uses: Asks) -> Any:
        """None if somebody interrupts it."""
        context = ToolPermissionContext(tool_use_id="toolu_2")
        asked = asyncio.ensure_future(self._can_use_tool(uses.tool, uses.given, context))
        interrupted = asyncio.create_task(self._interrupted.wait())
        try:
            await asyncio.wait([asked], timeout=0.01)  # So that what it tells is on its way.
            self._sdk.is_held = not asked.done()
            await asyncio.wait([asked, interrupted], return_when=asyncio.FIRST_COMPLETED)
            return asked.result() if asked.done() else None
        finally:
            asked.cancel()
            interrupted.cancel()
            self._sdk.is_held = False

    async def _is_interrupted(self) -> bool:
        self._sdk.is_held = True
        waits = [asyncio.create_task(each.wait()) for each in (self._sdk.go_on, self._interrupted)]
        try:
            await asyncio.wait(waits, return_when=asyncio.FIRST_COMPLETED)
        finally:
            for each in waits:
                each.cancel()
            self._sdk.is_held = False
        return self._interrupted.is_set()

    def _event(self, event: Json) -> StreamEvent:
        return StreamEvent("made up", self.session, event)

    def _result(self, count: int, **fields: Any) -> ResultMessage:
        done, self._asked = self._asked[:count], self._asked[count:]
        cost = self._sdk.costs[self.session] = self._sdk.costs.get(self.session, 0) + COST
        its: Json = {"subtype": "success", "is_error": False, "user_message_uuids": done, "total_cost_usd": cost}
        its |= fields | self._sdk.ends_with
        return ResultMessage(duration_ms=1, duration_api_ms=1, num_turns=2, session_id=self.session, **its)
