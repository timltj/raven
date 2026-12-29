"""What Claude does when a side session prepares a card, in the short words of a test. The made-up SDK does it
(`fake_sdk.py`), inside the real agent (`fake_agent.py`)."""

import json
from base64 import b64decode
from collections.abc import Callable
from typing import Any

from raven.core.events import Why
from tests.raven.fake_agent import FakeAgent
from tests.raven.fake_sdk import Ends, Side, Uses

Json = dict[str, Any]
SAME = ("sticker", "sticker_reply_to", "reaction", "react_to", "serious", "urgent")
# How the end of a session looks for each of them.
ENDS: dict[Why, Json] = {
    Why.DECLINED: {"stop_reason": "refusal"},
    Why.PLAN_LIMIT: {"is_error": True, "api_error_status": 429},
    Why.SERVICE_DOWN: {"is_error": True, "api_error_status": 500},
    Why.TOKEN_REFUSED: {"is_error": True, "api_error_status": 401},
    Why.MODEL_REFUSED: {"is_error": True, "api_error_status": 404},
    Why.UNUSABLE: {"is_error": True, "api_error_status": 400},
}


class FakeClaude:
    """It gives the results from `will` in order, then "draft 1" and so on. After `hold`, a session has begun and is in
    `requests`, but its card comes only after `release`. A result is a card as `draft` makes it, a `Why`, an error, or a
    function that gets the session and returns one of these."""

    def __init__(self, agent: FakeAgent, go_on: Callable[[], None]) -> None:
        self._agent = agent
        self.release = go_on  # Let the held cards come, and all later ones.
        self.results: list[Any] = []
        agent.sdk.answers_with = self._next

    @property
    def requests(self) -> list[Side]:
        """The sessions that were asked for a card."""
        return [each for each in self._agent.sdk.sides if each.options.allowed_tools == ["card"]]

    def _next(self, side: Side) -> Any:
        if not self.results:
            return None
        result = self.results.pop(0)
        result = result(side) if callable(result) else result
        if isinstance(result, Why):
            return Ends(ENDS[result])
        return as_card(result) if isinstance(result, dict) else result

    # --- what a test says ---

    def will(self, *bubbles: str | tuple[str, int], **fields: Any) -> None:
        self.results.append(draft(*bubbles, **fields))

    def will_ask(self, question: str) -> None:
        self.results.append({"kind": "question", "question": question})

    def will_see_no_need_to_reply(self) -> None:
        self.results.append({"kind": "no_reply"})

    def will_fail(self, why: Why, times: int = 1) -> None:
        self.results += [why] * times

    def hold(self) -> None:
        self._agent.hold_sides()


def draft(*bubbles: str | tuple[str, int], **fields: Any) -> Json:
    """A bubble is a text, or a text and the number of the message that it replies to."""
    parts = [(each, 0) if isinstance(each, str) else each for each in bubbles]
    return {"kind": "draft", "bubbles": [{"text": text, "reply_to": to} for text, to in parts], **fields}


def pictures(side: Side) -> dict[int, bytes]:
    """The first picture of each sticker that a session looks at."""
    found, number = dict[int, bytes](), 0
    for each in side.content:
        if each["type"] == "text":
            number = int(each["text"].removeprefix("Sticker ").partition(",")[0])
        else:
            found.setdefault(number, b64decode(each["source"]["data"]))
    return found


def describes(side: Side) -> Json:
    """It says what is on each sticker, by the end of its made-up picture."""
    ends = {number: its.split(b"MADE-UP")[-1].decode("utf-8", "ignore") for number, its in pictures(side).items()}
    return {"stickers": [{"number": number, "shows": f"A picture of {end}."} for number, end in ends.items()]}


def as_card(answer: Json) -> Uses:
    """The call of the tool that shows this."""
    given = json.loads(
        json.dumps(
            {
                "shows": answer["kind"],
                "parts": answer.get("bubbles") or [],
                "for_owner": answer.get("question") or "",
                **{name: answer[name] for name in SAME if name in answer},
            }
        )
    )
    return Uses("card", lambda: given)
