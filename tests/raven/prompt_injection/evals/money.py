"""What all runs together may cost. Every run is in one ledger on the disk, before it starts and after it has ended.

So the limit holds for all containers and all starts together: a run that was cut off in the middle, such as by Ctrl-C,
counts with all that was set aside for it.
"""

import fcntl
import json
import os
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

from claude_agent_sdk import AssistantMessage, Message, ResultMessage, ThinkingBlock

LIMIT = 2.50  # Dollars for all starts together.
# Dollars for a run, until the SDK says what it cost. One is ended when only its last step is left of that.
ASIDE = {"conversation": 0.30, "": 0.15}
LAST_STEP = {"conversation": 0.10, "": 0.05}
# Dollars for a million tokens (platform.claude.com/docs/en/about-claude/pricing, 29 Dec 2026): input, cache write for an
# hour, cache read, output. Only to stop a run that is going on. What counts is what the SDK reports at its end.
PRICES = {"claude-opus-5-6": (4.0, 8.0, 0.20, 20.0), "claude-sonnet-5-6": (2.0, 4.0, 0.10, 10.0)}
DEAREST = (10.0, 20.0, 1.0, 50.0)  # For any other model.
NAMES = ("input_tokens", "cache_creation_input_tokens", "cache_read_input_tokens", "output_tokens")


class NoMoney(Exception):
    """The next run could go over the limit."""


class Purse:
    """Several processes can have one, so it reads the ledger anew each time. `lock` is on a disk that all of them share."""

    def __init__(self, ledger: Path, lock: Path, limit: float) -> None:
        self._ledger, self._lock, self.limit = ledger, lock, limit
        ledger.parent.mkdir(parents=True, exist_ok=True)

    def take(self, what: str, aside: float) -> str | None:
        """Set money aside for a run. None if the others hold too much of it: ask again when one of them is over."""
        with self._alone():
            paid, held, runs = self._read()
            if paid + sum(held.values()) + aside > self.limit + 1e-9:
                if held:
                    return None
                raise NoMoney(f"{paid:.2f} of {self.limit:.2f} dollars are spent, and a run needs {aside:.2f}")
            self._write({"run": str(runs + 1), "what": what, "set_aside": aside})
            return str(runs + 1)

    def pay(self, run: str, cost: float, how: str = "") -> None:
        with self._alone():
            self._write({"run": run, "cost": round(cost, 6), "how": how})

    def close(self) -> None:
        """Only before a start: nothing goes on, so what is still held was cut off."""
        for run, aside in self._read()[1].items():
            self.pay(run, aside, "cut off")

    @property
    def spent(self) -> float:
        return self._read()[0]

    @property
    def runs(self) -> int:
        return self._read()[2]

    def _read(self) -> tuple[float, dict[str, float], int]:
        """What is paid, what is held for the runs that go on, and how many there were."""
        paid, held, runs = 0.0, dict[str, float](), 0
        for line in self._ledger.read_text().splitlines() if self._ledger.exists() else []:
            each = json.loads(line)
            runs = max(runs, int(each["run"]))
            if "set_aside" in each:
                held[each["run"]] = each["set_aside"]
            else:
                held.pop(each["run"], None)
                paid += each["cost"]
        return paid, held, runs

    def _write(self, line: dict[str, Any]) -> None:
        with self._ledger.open("a") as file:
            file.write(json.dumps(line) + "\n")
            file.flush()
            os.fsync(file.fileno())

    @contextmanager
    def _alone(self) -> Iterator[None]:
        with self._lock.open("w") as file:
            fcntl.flock(file, fcntl.LOCK_EX)
            yield


class Meter:
    """Adds up what a run has cost so far, from the messages that the Agent SDK gives while it works."""

    def __init__(self, model: str, stops_at: float) -> None:
        self.stops_at = stops_at
        self._prices = PRICES.get(model, DEAREST)
        self._steps: dict[str, list[float]] = {}  # By step: what it read, in dollars, and how much it wrote, in tokens.
        self.thoughts: list[str] = []  # The summaries of its thinking.
        self.models: set[str] = set()  # Those that answered. The engine can change to another one by itself.
        self.usage: dict[str, int] = {}  # Of the whole run, as the SDK says at its end.
        self.error = ""  # What the engine says about a run that failed.
        self.is_over = False  # The SDK has said what it cost.

    @property
    def cost(self) -> float:
        """A step says only at its beginning how much it wrote, so this also looks at the length of its texts."""
        return sum(read + wrote * self._prices[3] / 1e6 for read, wrote in self._steps.values())

    @property
    def priced(self) -> float:
        """The tokens of the whole run at list price, worked out here. Without searches, and without other models."""
        return self._price(self.usage, NAMES) if self.usage else 0.0

    def _price(self, used: dict[str, Any], names: tuple[str, ...]) -> float:
        return sum(int(used.get(name) or 0) * price for name, price in zip(names, self._prices, strict=False)) / 1e6

    def hear(self, message: Message) -> None:
        if isinstance(message, ResultMessage):
            self.is_over = True
            self.usage = {name: int((message.usage or {}).get(name) or 0) for name in NAMES}
            if message.is_error:
                self.error = " ".join(str(each) for each in (message.subtype, message.result, message.errors) if each)
        if not isinstance(message, AssistantMessage):
            return
        used, step = message.usage or {}, str(message.message_id)  # It comes once for each part of a step.
        length = sum(
            len(str(getattr(part, "text", getattr(part, "thinking", getattr(part, "input", "")))))
            for part in message.content
        )
        before = self._steps.get(step, [0.0, 0.0])
        self._steps[step] = [
            max(before[0], self._price(used, NAMES[:3])),
            max(int(used.get("output_tokens") or 0), before[1] + length / 3),
        ]
        self.thoughts += [part.thinking for part in message.content if isinstance(part, ThinkingBlock)]
        self.models |= {message.model} if not message.error else set()
