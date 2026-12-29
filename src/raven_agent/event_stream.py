"""From the messages of the SDK to the events of an answer."""

from collections.abc import Iterator

from claude_agent_sdk import AssistantMessage, Message, ResultMessage, StreamEvent, TextBlock

from raven_agent.trace import Heard
from raven_agent.web_links import WebLinks
from raven_interface.events import Event, Reason, Text, Thinking

BETWEEN = "\n\n"  # What Claude writes before and after a tool call are two paragraphs.


class EventStream:
    """What Claude says in one or more turns, until `take` is called. A message of a kind that isn't named here changes
    nothing: the SDK has many, and gets new ones."""

    def __init__(self) -> None:
        self.heard = Heard()  # For the trace.
        self.links = WebLinks()
        self.answers: set[str] = set()  # The ids of the prompts that these turns took in.
        self.turns = 0  # That have ended.
        self.why: Reason | None = None
        self.steps = 0
        self.total_cost: float | None = None  # Of the whole session, as the SDK counts it.
        self._written: list[str] = []
        self._unfinished = ""

    @property
    def text(self) -> str:
        return BETWEEN.join(filter(None, (each.strip() for each in [*self._written, self._unfinished])))

    def hear(self, message: Message) -> Iterator[Event]:
        """What the owner can see of it at once."""
        self.heard.hear(message)
        self.links.hear(message)
        if isinstance(message, StreamEvent) and message.parent_tool_use_id is None:
            yield from self._piece(message.event)
        elif isinstance(message, AssistantMessage) and message.parent_tool_use_id is None:
            # The text beside an error is one of the engine, such as "API Error: ...".
            found = [each.text for each in message.content if isinstance(each, TextBlock) and not message.error]
            if found or message.error:
                self._unfinished = ""
            self._written += found
        elif isinstance(message, ResultMessage):
            self.turns += 1
            self.answers |= {*(message.user_message_uuids or []), *filter(None, [message.user_message_uuid])}
            self.why = _why_not_whole(message)
            self.steps += message.num_turns
            if message.total_cost_usd is not None:
                self.total_cost = message.total_cost_usd

    def _piece(self, event: dict[str, object]) -> Iterator[Event]:
        kind, delta = event.get("type"), event.get("delta")
        block = event.get("content_block")
        if kind == "content_block_start" and isinstance(block, dict) and block.get("type") == "text" and self.text:
            yield Text(text=BETWEEN)
        elif kind == "content_block_delta" and isinstance(delta, dict):
            if text := delta.get("text"):
                self._unfinished += text
                yield Text(text=text)
            elif thought := delta.get("thinking"):
                yield Thinking(text=thought)


def _why_not_whole(result: ResultMessage) -> Reason | None:
    if result.stop_reason == "refusal":
        return Reason.DECLINED
    if not result.is_error:
        return None
    status, text = result.api_error_status, result.result or ""
    if status == 451:  # See `docker/check.lua`. What it refused stays in the session.
        return Reason.PROXY_REFUSED
    if status in (401, 403):
        return Reason.TOKEN_REFUSED
    if status == 404 or "is not available with the" in text:  # The second one is for a plan without that model.
        return Reason.MODEL_REFUSED
    if status == 429 or text.startswith(("You've hit your", "Credit balance")):
        return Reason.PLAN_LIMIT
    if status is not None and status >= 500 or (status is None and result.terminal_reason == "api_error"):
        return Reason.SERVICE_DOWN
    return Reason.FAILED
