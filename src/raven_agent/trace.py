"""Notes what the SDK says and when, for the trace of an answer or of a side session. The bot writes the trace."""

import json
import os.path
import time
from collections.abc import Iterable, Sequence
from pathlib import Path
from typing import Any

from claude_agent_sdk import (
    AssistantMessage,
    ClaudeAgentOptions,
    Message,
    ServerToolUseBlock,
    StreamEvent,
    TextBlock,
    ThinkingBlock,
    ToolResultBlock,
    ToolUseBlock,
    UserMessage,
)

from raven_interface.tools import GREP, READ, READS_NO_CHAT
from raven_interface.trace import CHATS, CLAUDE, Trace

Json = dict[str, Any]
# What these give is Claude's own words, from the web, a sentence of the app, or the owner's answer. Any other tool can give
# what is in a file that somebody attached.
QUOTED = READS_NO_CHAT | {"Agent", "Task"}
FINDS = {READ, GREP}  # These can be quoted if they looked only at the chats, and not at the attachments.
TOKENS = ("input_tokens", "cache_read_input_tokens", "cache_creation_input_tokens", "output_tokens")


class Heard:
    """Give it each message of the SDK as it comes. At the end, `trace` has all of them."""

    def __init__(self) -> None:
        self._began = time.time_ns()
        self._messages: list[tuple[int, Message]] = []

    def hear(self, message: Message) -> None:
        if isinstance(message, AssistantMessage | UserMessage) or _final_tokens(message):
            self._messages.append((time.time_ns(), message))

    def trace(self, options: ClaudeAgentOptions, session: str, asked: list[str], is_whole: bool = True) -> Trace | None:
        """None if it can't be made: no answer fails because of its trace."""
        try:
            prompt = options.system_prompt
            its = {
                "session": session,
                "model": _model(self._messages) or options.model or "",
                "effort": str(options.effort or ""),
                "began": self._began,
                "ended": time.time_ns(),
                "instructions": prompt.get("append", "") if isinstance(prompt, dict) else prompt or "",
                "asked": asked,
                "steps": [*self._steps([Path(CHATS)]).values()],
                "is_whole": is_whole,
            }
            # The engine can cut a text in the middle of an emoji, and half of one can't be sent.
            text = json.dumps(its, ensure_ascii=False).encode(errors="replace")
            return Trace.model_validate_json(text)
        except Exception:  # Its text can quote a chat.
            return None

    def _steps(self, may_quote: Sequence[Path]) -> dict[str, Json]:
        """In the order in which they began. The SDK gives each part of an answer as a message of its own, and those of one
        answer have the same id."""
        steps: dict[str, Json] = {}
        waited: dict[str, int] = {}  # When the latest thing came that Claude, or this subagent, waited for.
        writes: dict[str, str] = {}  # The last step of Claude itself, or of this subagent.
        ended = time.time_ns()
        for at, message in self._messages:
            assert isinstance(message, AssistantMessage | UserMessage | StreamEvent)
            within = message.parent_tool_use_id or ""
            subagent = steps.get(within)
            while subagent:  # The SDK says at once that it has started, and that isn't the end of it.
                subagent["ended"] = max(subagent["ended"], at)
                subagent = steps.get(subagent["within"])
            if isinstance(message, StreamEvent):
                if (key := writes.get(within)) and (tokens := _final_tokens(message)):
                    steps[key]["tokens"] |= tokens
            elif isinstance(message, AssistantMessage):
                key = writes[within] = f"answer {message.message_id or at}"
                since = waited.get(within) or (steps[within]["began"] if within in steps else self._began)
                step = steps.setdefault(key, _step(key, within, CLAUDE, since, at, result={}))
                step |= {
                    "ended": at,
                    "result": _with(step["result"], message.content),
                    "tokens": step["tokens"] | _count(message.usage),
                }
                for each in message.content:
                    if isinstance(each, ToolUseBlock | ServerToolUseBlock):
                        steps[each.id] = _step(each.id, within, each.name, at, ended, given=each.input)
            elif isinstance(message.content, list):
                for each in message.content:
                    if isinstance(each, ToolResultBlock) and (call := steps.get(each.tool_use_id)):
                        waited[within] = at
                        name = call["name"]
                        is_ours = name in QUOTED or (
                            name in FINDS and (bool(each.is_error) or _is_in(call["given"], may_quote))
                        )
                        result = _without_files(each.content) if is_ours else _size(each.content)
                        call |= {"ended": at, "result": result, "failed": bool(each.is_error)}
        return steps


def _step(number: str, within: str, name: str, began: int, ended: int, given: Any = None, result: Any = None) -> Json:
    its = {"id": number, "within": within, "name": name, "began": began, "ended": ended}
    return {**its, "given": given, "result": result, "failed": False, "tokens": {}}


def _model(messages: Iterable[tuple[int, Message]]) -> str:
    """The one that answered. A subagent can have another one."""
    for _, each in messages:
        if isinstance(each, AssistantMessage) and not each.parent_tool_use_id and not each.error:
            return each.model
    return ""


def _final_tokens(message: Message) -> dict[str, int]:
    """How much Claude wrote is known only at the end of its answer."""
    is_end = isinstance(message, StreamEvent) and message.event.get("type") == "message_delta"
    return _count(message.event.get("usage")) if is_end and isinstance(message, StreamEvent) else {}


def _count(usage: Json | None) -> dict[str, int]:
    return {name: int(usage[name]) for name in TOKENS if usage and usage.get(name)}


def _with(result: Json, content: Iterable[object]) -> Json:
    """What Claude did in this step until now, and these parts of it."""
    thinking, text, calls = result.get("thinking", ""), result.get("text", ""), [*result.get("calls", [])]
    for part in content:
        match part:
            case ThinkingBlock():
                thinking = f"{thinking}\n\n{part.thinking}".strip()
            case TextBlock():
                text = f"{text}\n\n{part.text}".strip()
            case ToolUseBlock() | ServerToolUseBlock():
                calls.append({"tool": part.name, "input": part.input})
    found = {"thinking": thinking, "text": text, "calls": calls}
    return {name: each for name, each in found.items() if each}


def _is_in(given: Any, places: Sequence[Path]) -> bool:
    """If this call looked only there. Without a path, Grep looks at the work folder."""
    path = given.get("file_path") or given.get("path") if isinstance(given, dict) else None
    # The text of the path decides, so nothing on the disk is looked at.
    return isinstance(path, str) and any(Path(os.path.normpath(path)).is_relative_to(each) for each in places)


def _size(content: Any) -> Any:
    """Only the kind and the size of each part."""
    if isinstance(content, str):
        return {"type": "file", "is_a": "text", "bytes": len(content.encode(errors="replace"))}
    if isinstance(content, list):
        return [_size(each) for each in content]
    if isinstance(content, dict) and isinstance(content.get("text"), str):
        return _size(content["text"])
    return _without_files(content)


def _without_files(content: Any) -> Any:
    """What a tool gave, with only the kind and the size of each picture and file in it."""
    if isinstance(content, list):
        return [_without_files(each) for each in content]
    if not isinstance(content, dict):
        return content
    inside = content.get("source")
    source = inside if isinstance(inside, dict) else content
    if isinstance(data := source.get("data"), str):
        is_a = source.get("media_type") or source.get("mimeType") or ""
        return {"type": content.get("type"), "is_a": is_a, "bytes": len(data) * 3 // 4}
    return {name: _without_files(each) for name, each in content.items()}
