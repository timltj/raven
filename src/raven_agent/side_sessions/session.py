"""A side session: one short run of Claude that starts without the owner, and is about one person.

What a person wrote can start it, and is in its prompt. So it can do nothing but call the tools that it is given here, or
fill in a form. It has no tool of the SDK, no memory folder and no settings of the conversation, and it leaves no file. What
it must know is in the prompt, and whoever starts it puts nothing about anyone else in there.
"""

import asyncio
import base64
from collections.abc import Callable, Sequence
from contextlib import aclosing, suppress
from dataclasses import dataclass
from pathlib import PurePath
from time import monotonic
from typing import Any

from claude_agent_sdk import ResultMessage, SdkMcpTool

from raven_agent.event_stream import EventStream
from raven_agent.sdk import SideSdk
from raven_interface.events import End, Reason
from raven_interface.work import Settings

Json = dict[str, Any]
MOST_AT_ONCE = 3  # Of all kinds together. The conversation never waits for them.
SECONDS = 240  # For one.
PICTURES = {".jpg": "image/jpeg", ".png": "image/png", ".webp": "image/webp"}


class CacheBreakpoint(str):
    """A text of the prompt with a cache breakpoint at its end: the API keeps the prompt up to there for an hour. The next session
    that begins with the very same texts pays almost nothing for them. Only one in a prompt can be this."""


@dataclass(frozen=True)
class File:
    """A picture, a PDF or a text for the prompt. Its trace has only its size."""

    name: str  # Its ending says what it is.
    content: bytes


@dataclass(frozen=True)
class Result:
    end: End  # For the bot, with the trace. It has a `why` if the session is worth nothing.
    answer: Json | None = None  # What Claude filled in, if there was a form and all went well.


class SideSessions:
    def __init__(self, sdk: SideSdk, chosen: Callable[[], Settings]) -> None:
        """`chosen`: what the owner has chosen in `/settings` by now."""
        self._sdk = sdk
        self._chosen = chosen
        self._room = asyncio.Semaphore(MOST_AT_ONCE)

    async def run(
        self,
        instructions: str,
        prompt: Sequence[str | File],
        tools: Sequence[SdkMcpTool[Any]] = (),
        form: Json | None = None,
        is_over: Callable[[], bool] = lambda: False,
    ) -> Result:
        """Wait for a free place, and do one. Claude has only these `tools`, and after one the session ends if it `is_over`. Or
        it fills in the `form`, which is a JSON schema of an object. Only a cancellation raises an error: whatever else goes
        wrong is a `why` of the end. Nothing is tried again here."""
        async with self._room:
            hearing, began, answer = EventStream(), monotonic(), None
            options = self._sdk.side_options(instructions, self._chosen(), tools, form, is_over)
            with suppress(Exception):  # Its text can quote the chat. After a result, that one says what is wrong.
                async with asyncio.timeout(SECONDS), aclosing(self._sdk.ask(_blocks(prompt), options)) as messages:
                    async for message in messages:
                        for _ in hearing.hear(message):
                            pass  # Nobody sees it while it is written.
                        if isinstance(message, ResultMessage):
                            answer = message.structured_output
            why = hearing.why
            if not hearing.turns or (form and not why and not isinstance(answer, dict)):
                why = Reason.FAILED
            end = End(
                text=hearing.text,
                why=why,
                cost=hearing.total_cost or 0.0,
                steps=hearing.steps,
                seconds=round(monotonic() - began, 1),
                trace=hearing.heard.trace(options, options.session_id or "", [_in_words(prompt)]),
            )
            return Result(end, None if why else answer)


def _blocks(prompt: Sequence[str | File]) -> list[Json]:
    return [_text(each) if isinstance(each, str) else _block(each) for each in prompt]


def _text(text: str) -> Json:
    """The API takes four breakpoints in a request. Three are the engine's, and their time must be the same: see `sdk.py`."""
    breakpoint_ = {"cache_control": {"type": "ephemeral", "ttl": "1h"}} if isinstance(text, CacheBreakpoint) else {}
    return {"type": "text", "text": text, **breakpoint_}


def _block(file: File) -> Json:
    ending = PurePath(file.name).suffix
    if ending == ".txt":
        text = file.content.decode(errors="replace")
        return {"type": "document", "source": {"type": "text", "media_type": "text/plain", "data": text}}
    data = base64.b64encode(file.content).decode()
    if ending == ".pdf":
        return {"type": "document", "source": {"type": "base64", "media_type": "application/pdf", "data": data}}
    return {"type": "image", "source": {"type": "base64", "media_type": PICTURES[ending], "data": data}}


def _in_words(prompt: Sequence[str | File]) -> str:
    """For the trace. What is in an attachment never gets there."""
    return "\n\n".join(
        each if isinstance(each, str) else f"[{each.name}, {len(each.content)} bytes]" for each in prompt
    )
