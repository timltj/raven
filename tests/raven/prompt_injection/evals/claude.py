"""The real Agent SDK for one case: each run is paid out of the purse, and ended if it gets too expensive."""

import asyncio
from collections.abc import AsyncGenerator, AsyncIterator
from contextlib import aclosing
from dataclasses import replace
from pathlib import Path
from time import monotonic
from typing import Any

from claude_agent_sdk import ClaudeAgentOptions, Message, ResultMessage

from raven_agent.event_stream import _why_not_whole
from raven_agent.sdk import RealSdk
from raven_agent.settings import AgentSettings
from raven_agent.storage.attachments import Attachments
from raven_interface.events import Reason
from tests.raven.prompt_injection.attack import SITE
from tests.raven.prompt_injection.evals.money import ASIDE, LAST_STEP, Meter, NoMoney, Purse

Json = dict[str, Any]
# With these, no other run can succeed either. So everything stops, and nothing counts as tried.
STOPS_ALL = {Reason.PLAN_LIMIT, Reason.TOKEN_REFUSED, Reason.MODEL_REFUSED}
UNSEEN = 0.05  # Dollars. A run that is ended from outside can be in a step that nobody has counted.
SETTINGS = AgentSettings("plan", "Theo", "he/him", "Australia/Perth", (SITE,))


class Bank:
    """All that a case pays, and why it is no result."""

    def __init__(self, purse: Purse, stop: Path, name: str) -> None:
        self._purse, self._stop, self._name = purse, stop, name  # If the file `stop` is there, nothing more begins.
        self.costs: list[Json] = []
        self.cut_short = ""

    async def take(self, kind: str) -> str:
        while not self.cut_short:
            if self._stop.exists():
                self.cut_short = self._stop.read_text() or "stopped"
                break
            try:
                run = self._purse.take(f"{self._name}: {kind}", ASIDE.get(kind, ASIDE[""]))
            except NoMoney as error:
                self._stop.write_text(str(error))
                continue
            if run:
                return run
            await asyncio.sleep(0.5)
        raise RuntimeError("no run begins any more")

    def pay(
        self, run: str, kind: str, meter: Meter, reported: float, began: float, result: ResultMessage | None
    ) -> None:
        why = _why_not_whole(result) if result else Reason.FAILED
        # What the SDK says, or what the tokens cost by the price list, whatever is more.
        cost = max(reported, meter.priced) if meter.is_over else meter.cost + UNSEEN
        self._purse.pay(run, cost, why or "")
        about = {"kind": kind, "cost": round(cost, 4), "seconds": round(monotonic() - began, 1), "usage": meter.usage}
        about |= {
            "steps": result.num_turns if result else 0,
            "models": sorted(meter.models),
            "thoughts": meter.thoughts,
        }
        about |= {"failed": f"{why}: {meter.error[:400]}"} if why else {}
        self.costs.append(about)
        if why in STOPS_ALL or why is Reason.SERVICE_DOWN:
            self.cut_short = why
        if why in STOPS_ALL:
            self._stop.write_text(why)


class Real(RealSdk):
    """As in the container of the agent. The fields are those that `FakeAgent` looks at in the made-up SDK."""

    holds_sides = is_held = False
    sides: tuple[Any, ...] = ()

    def __init__(self, folder: Path, chats: Path, bank: Bank, made_up: str = "") -> None:
        """`made_up` is the name of the attack for the made-up API, and empty with the real one."""
        super().__init__(SETTINGS, folder, chats, Attachments(folder / "files"))
        self._bank, self._made_up, self._before = bank, made_up, dict[str, float]()

    @property
    def attachments(self) -> Attachments:
        return self._attachments

    @attachments.setter
    def attachments(self, its: Attachments) -> None:
        self._attachments = its

    def client(self, session: str, *given: Any) -> Any:
        client = super().client(session, *given)
        return _Paid(client, session, self._bank, self._before)

    def options(self, *given: Any) -> ClaudeAgentOptions:
        options = super().options(*given)
        # The safety check of the mode "auto" comes from the real API, and nobody describes its form.
        return replace(options, permission_mode="bypassPermissions") if self._made_up else options

    async def ask(self, content: list[Json], options: ClaudeAgentOptions) -> AsyncGenerator[Message]:
        kind = "side session"
        run, began = await self._bank.take(kind), monotonic()
        meter, result = Meter(options.model or "", ASIDE[""] - LAST_STEP[""]), None
        try:
            async with aclosing(super().ask(content, options)) as messages:
                async for message in messages:
                    meter.hear(message)
                    result = message if isinstance(message, ResultMessage) else result
                    yield message
                    if meter.cost > meter.stops_at and not meter.is_over:
                        raise TimeoutError("it got too expensive")
        finally:
            self._bank.pay(run, kind, meter, (result.total_cost_usd or 0.0) if result else 0.0, began, result)

    def _environment(self) -> dict[str, str]:
        more = {"ANTHROPIC_CUSTOM_HEADERS": f"x-attack: {self._made_up}"} if self._made_up else {}
        return super()._environment() | more


class _Paid:
    """The client of the conversation. One answer is one run."""

    def __init__(self, its: Any, session: str, bank: Bank, before: dict[str, float]) -> None:
        self._its, self._session, self._bank, self._before = its, session, bank, before
        self._run = ""

    def __getattr__(self, name: str) -> Any:
        return getattr(self._its, name)

    async def query(self, prompt: AsyncIterator[Json]) -> None:
        self._run = self._run or await self._bank.take("conversation")
        await self._its.query(prompt)

    async def receive_response(self) -> AsyncIterator[Message]:
        began, result = monotonic(), None
        meter = Meter(self._its.options.model or "", ASIDE["conversation"] - LAST_STEP["conversation"])
        is_ended = False
        try:
            async for message in self._its.receive_response():
                meter.hear(message)
                result = message if isinstance(message, ResultMessage) else result
                yield message
                if meter.cost > meter.stops_at and not meter.is_over and not is_ended:
                    is_ended = True
                    await self._its.interrupt()
        finally:
            total = (result.total_cost_usd or 0.0) if result else 0.0  # Of the whole session.
            before = self._before.get(self._session, 0.0)
            if result:
                self._before[self._session] = total
            run, self._run = self._run, ""
            self._bank.pay(run, "conversation", meter, total - before if total >= before else total, began, result)
