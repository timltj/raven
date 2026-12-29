"""Raven's own tools for Claude, in one MCP server that runs in this program. All other tools are those of the SDK."""

import asyncio
import json
from collections.abc import Callable
from typing import Any

from claude_agent_sdk import McpSdkServerConfig, create_sdk_mcp_server, tool

from raven_agent.jobs import Job
from raven_agent.storage.attachments import Attachments
from raven_interface.attachments import OWN
from raven_interface.events import Card, CardFields, ShowStickers
from raven_interface.tools import SERVER

ABOUT_CARD = (
    "Show the owner a card for one chat: a draft, a question to the owner, or that no reply is needed. It takes "
    "the place of the card that the chat has. It sends nothing: only the owner can, with a tap on the card."
)
ABOUT_FILE = (
    "What is in the attachment of a message: a photo, a PDF, a text, a video, a zip or an Office file. It gives you the paths "
    "of files that you can open with Read, or the reason why it can't be opened. The owner hears that reason too. `chat` and "
    f"`number` are those of the message in the chats. For what the owner sent to you here, `chat` is {OWN}."
)
ABOUT_GET_STICKERS = (
    "The pictures of stickers, by their ids from stickers.jsonl. For each one, it gives you the paths of files that you can "
    "open with Read, or the reason why there is none."
)
ABOUT_SHOW_STICKERS = (
    "Show the owner stickers in their chat with you, in this order, so that they can choose. Each one is a message of its own, "
    "and there is no limit. Nobody else sees them. If the owner replies to one, you hear its id."
)
NOBODY = "There is no card: the owner stopped this, or Raven can't show one now."
STOPPED = "the owner stopped this."

Current = Callable[[], Job | None]  # The job that Claude works on now.


def our_tools(current: Current, attachments: Attachments) -> McpSdkServerConfig:
    @tool("card", ABOUT_CARD, CardFields.model_json_schema())
    async def card(given: dict[str, Any]) -> dict[str, Any]:
        fields = CardFields.model_validate(given).model_dump()
        job = current()
        answer = await job.ask(lambda number: Card(id=number, **fields)) if job else None
        return _text(answer.said if answer else NOBODY)

    @tool("get_file", ABOUT_FILE, {"chat": int, "number": int})
    async def get_file(asked: dict[str, Any]) -> dict[str, Any]:
        job = current()
        about = await attachments.get(asked["chat"], asked["number"], job) if job else {"problem": STOPPED}
        return _text(json.dumps(about, ensure_ascii=False))

    @tool("get_stickers", ABOUT_GET_STICKERS, {"ids": list[str]})
    async def get_stickers(asked: dict[str, Any]) -> dict[str, Any]:
        if (job := current()) is None:
            return _text(STOPPED)
        found = await asyncio.gather(*(attachments.get_sticker(each, job) for each in asked["ids"]))
        return _text(json.dumps(found, ensure_ascii=False))

    @tool("show_stickers", ABOUT_SHOW_STICKERS, {"ids": list[str]})
    async def show_stickers(given: dict[str, Any]) -> dict[str, Any]:
        job = current()
        answer = await job.ask(lambda number: ShowStickers(id=number, stickers=given["ids"])) if job else None
        return _text(answer.said if answer else STOPPED)

    return create_sdk_mcp_server(SERVER, tools=[card, get_file, get_stickers, show_stickers])


def _text(text: str) -> dict[str, Any]:
    return {"content": [{"type": "text", "text": text}]}
