"""The links that the web gave in an answer. The bot lets only links open that the owner, a person or the web wrote, and only
the agent sees what the web gave."""

import json
import re

from claude_agent_sdk import AssistantMessage, Message, ToolResultBlock, ToolUseBlock, UserMessage

WEB = {"WebSearch", "WebFetch"}
LINK = re.compile(r"https?://[^\s\"'<>()\[\]{}\\`|*]+", re.IGNORECASE)
AFTER_LINK = ".,;:!?"
MOST = 500


class WebLinks:
    def __init__(self) -> None:
        self._calls: dict[str, str] = {}  # What Claude gave to each call.
        self._found: dict[str, None] = {}

    @property
    def all(self) -> list[str]:
        return [*self._found][-MOST:]

    def hear(self, message: Message) -> None:
        if not isinstance(message, AssistantMessage | UserMessage) or isinstance(message.content, str):
            return
        for each in message.content:
            if isinstance(each, ToolUseBlock) and each.name in WEB:
                self._calls[each.id] = json.dumps(each.input, ensure_ascii=False)
            elif isinstance(each, ToolResultBlock) and (given := self._calls.get(each.tool_use_id)) is not None:
                for link in LINK.findall(json.dumps(each.content, ensure_ascii=False)):
                    link = link.rstrip(AFTER_LINK)
                    if link not in given:  # A search repeats its question, and Claude wrote that.
                        self._found[link] = None
