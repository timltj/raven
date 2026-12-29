"""One side session: a prompt goes in, and its result comes out. `test_side_sessions_in_docker.py` has the same with the real
engine."""

import asyncio
from pathlib import Path
from typing import Any

import pytest
from claude_agent_sdk import SdkMcpTool, tool

from raven_agent.choices import Chosen
from raven_agent.side.session import MOST_AT_ONCE, File, Result, SideSessions
from raven_agent.skills import Skills
from raven_interface.events import Reason
from raven_interface.work import Settings
from tests.raven.fake_sdk import COST, Ends, FakeSdk, Uses

FORM = {"type": "object", "properties": {"text": {"type": "string"}}, "required": ["text"]}


class There:
    def __init__(self, folder: Path) -> None:
        self.sdk = FakeSdk()
        self.chosen = Chosen(folder / "settings.json", self.sdk.models, Skills(folder / "work"))
        self.shown: list[str] = []

    def run(self, *prompt: str | File, **more: Any) -> Result:
        return asyncio.run(SideSessions(self.sdk, self.chosen).run("RULES", prompt or ("hi",), **more))

    @property
    def show(self) -> SdkMcpTool[Any]:
        @tool("show", "Show it", {"text": str})
        async def show(given: dict[str, Any]) -> dict[str, Any]:
            self.shown.append(given["text"])
            return {"content": [{"type": "text", "text": "It is there."}]}

        return show


@pytest.fixture
def there(tmp_path: Path) -> There:
    return There(tmp_path)


def test_claude_fills_in_a_form(there: There) -> None:
    there.sdk.side_will({"text": "Has a cat."})
    result = there.run("The memory.", form=FORM)
    assert result.answer == {"text": "Has a cat."}
    assert (result.end.why, result.end.cost, result.end.steps) == (None, COST, 2)


def test_claude_calls_only_the_tools_that_it_was_given(there: There) -> None:
    there.sdk.side_will(Uses("show", lambda: {"text": "hello"}), "Done.")
    result = there.run(tools=[there.show])
    assert there.shown == ["hello"] and there.sdk.sides[0].heard == ["It is there."]
    assert result.end.text == "Done." and result.end.why is None and result.answer is None


def test_the_model_and_the_effort_are_those_of_the_conversation(there: There) -> None:
    there.chosen.now = Settings(model="other", effort="high")
    there.run()
    options = there.sdk.sides[0].options
    assert (options.model, options.effort, options.system_prompt) == ("other", "high", "RULES")


def test_files_are_in_the_prompt_and_the_trace_has_only_their_size(there: There) -> None:
    there.run("Look:", File("1.jpg", b"PICTURE"), File("2.pdf", b"PDF"), File("3.txt", b"SECRET"))
    kinds = [(each["type"], each.get("source", {}).get("media_type")) for each in there.sdk.sides[0].content]
    assert kinds == [
        ("text", None),
        ("image", "image/jpeg"),
        ("document", "application/pdf"),
        ("document", "text/plain"),
    ]
    trace = there.run("Look:", File("3.txt", b"SECRET")).end.trace
    assert trace and trace.asked == ["Look:\n\n[3.txt, 6 bytes]"] and trace.instructions == "RULES"


@pytest.mark.parametrize(
    ("does", "why"),
    [
        (RuntimeError("PRIVATE"), Reason.FAILED),
        (Ends({"is_error": True, "api_error_status": 429}), Reason.PLAN_LIMIT),
        (Ends({"is_error": True, "api_error_status": 400}), Reason.FAILED),
        (Ends({"stop_reason": "refusal"}), Reason.DECLINED),
        ("only words", Reason.FAILED),  # And the form is empty.
    ],
)
def test_whatever_goes_wrong_is_a_reason_and_there_is_no_answer(there: There, does: Any, why: Reason) -> None:
    there.sdk.side_will(does)
    result = there.run(form=FORM)
    assert (result.end.why, result.answer) == (why, None) and result.end.trace


def test_one_that_never_ends_is_over_after_its_time(there: There, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("raven_agent.side.session.SECONDS", 0.01)
    there.sdk.holds_sides = True
    assert there.run().end.why is Reason.FAILED and not there.sdk.sides[0].goes_on


def test_no_more_than_three_go_on_at_once(there: There) -> None:
    async def many() -> None:
        side = SideSessions(there.sdk, there.chosen)
        there.sdk.holds_sides = True
        all_of_them = asyncio.gather(*(side.run("RULES", ["hi"]) for _ in range(MOST_AT_ONCE + 2)))
        await asyncio.sleep(0.01)
        assert len(there.sdk.sides) == 3
        there.sdk.sides_go_on.set()
        await all_of_them

    asyncio.run(many())
    assert len(there.sdk.sides) == 5 and there.sdk.sides_at_once == 3
