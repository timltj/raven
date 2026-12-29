"""Stops the bot or the agent at one exact moment, as a crash or a power cut does, and starts it again on what is on the
disk."""

import sys
from collections.abc import Callable
from typing import Any

import pytest

from raven.core.files import write_whole
from raven_agent.files.disk import write_whole as write_in_agent
from tests.raven.fake_agent import Crashed
from tests.raven.world import Stopped, World


def patch_writes(patch: pytest.MonkeyPatch, write: Callable[..., None], package: str = "raven") -> None:
    """Put this in place of `write_whole`. Each module that writes a file by itself has the name of its own."""
    for name, module in list(sys.modules.items()):
        if name.startswith(f"{package}.") and hasattr(module, "write_whole"):
            patch.setattr(module, "write_whole", write)


class Stop:
    def __init__(self, world: World, patch: pytest.MonkeyPatch) -> None:
        self._world = world
        self.happened = False
        self._writes = self._calls = -1  # How many are left until the stop. Below 0, it never comes.
        self._moments = -1  # The same, but for `at_moment`.
        self._after = False  # The stop comes after the write or the call took effect.
        self._method = ""
        self._is_gone = False  # Since the stop. Until `restart`, nothing of the app may go on.
        patch_writes(patch, self._write)
        self._call = world.telegram.call
        patch.setattr(world.telegram, "call", self._call_telegram)

    def at_write(self, nth: int, after: bool) -> None:
        self._writes, self._calls, self._after = nth, -1, after

    def at_call(self, nth: int, after: bool) -> None:
        """Counts all calls but the ones for updates."""
        self._calls, self._writes, self._after = nth, -1, after

    def after_call(self, method: str, nth: int) -> None:
        self._calls, self._after, self._method = nth, True, method

    def at_moment(self, nth: int) -> None:
        """Counts what is right before and right after each write and each call but the ones for updates."""
        self._moments = nth

    def restart(self) -> None:
        """Start the app again, and let it do all that is due."""
        self._writes = self._calls = self._moments = -1
        self._is_gone = False
        self._world.start()
        self._world.settle()

    def _write(self, *args: Any) -> None:
        self._still_there()
        if self._moments > 0:
            self._around(lambda: write_whole(*args))
            return
        self._writes = self._at(self._writes, lambda: write_whole(*args))[0]

    def _call_telegram(self, method: str, **params: Any) -> Any:
        self._still_there()
        if method == "getUpdates" or self._method not in ("", method):
            return self._call(method, **params)
        if self._moments > 0:
            return self._around(lambda: self._call(method, **params))
        self._calls, result = self._at(self._calls, lambda: self._call(method, **params))
        return result

    def _around(self, do: Callable[[], Any]) -> Any:
        self._moment()
        result = do()
        self._moment()
        return result

    def _moment(self) -> None:
        self._moments -= 1
        if self._moments == 0:
            self.happened = self._is_gone = True
            raise Stopped

    def _still_there(self) -> None:
        if self._is_gone:
            raise Stopped

    def _at(self, left: int, do: Callable[[], Any]) -> tuple[int, Any]:
        if left != 1:
            return left - 1, do()
        self._writes = self._calls = -1
        self.happened = True
        if self._after:
            do()
        raise Stopped


class AgentStop:
    """The same for the agent. A moment is right before and right after each write, and before each piece of an answer to the
    bot: a status, an event of a stream, and its end."""

    def __init__(self, world: World, patch: pytest.MonkeyPatch) -> None:
        self._world = world
        self.happened = False
        self.in_work = 0  # Pieces of work, when it stopped: Claude was asked, and there is no end yet.
        self._moments = -1
        patch_writes(patch, self._write, "raven_agent")
        world.agent.on_part = self._moment

    def at_moment(self, nth: int) -> None:
        self._moments = nth

    def restart(self) -> None:
        self._moments = -1
        self._world.agent.stop()
        self._world.agent.start()
        self._world.settle()

    def _write(self, *args: Any) -> None:
        self._moment()
        write_in_agent(*args)
        self._moment()

    def _moment(self) -> None:
        agent = self._world.agent
        if self.happened and not agent.is_on and self._moments == 0:
            raise Crashed  # What still runs in its loop can write nothing any more.
        self._moments -= 1
        if self._moments == 0:
            self.happened = True
            self.in_work = agent.in_work
            agent.crash()
