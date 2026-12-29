"""The calls to the agent. `raven_interface` says what goes over the line.

All but `choices`, `choose` and `is_there` can take long, so only the thread of a run may call them, and never the loop.
"""

from collections.abc import Callable
from typing import Any

import httpx2

from raven_interface.attachments import FileGiven, FileOpened
from raven_interface.events import ALIVE_EVERY, EVENT, End, Event
from raven_interface.work import HOST, PORT, Answer, Choices, Known, Memory, Settings, Took, Work

ADDRESS = f"http://{HOST}:{PORT}"
CONNECTS_WITHIN = 5
OPENS_WITHIN = 60  # An attachment can wait until others are open.
CHOOSES_WITHIN = httpx2.Timeout(2, connect=1)  # The loop waits for these calls, and for no other one.
GONE = 410


class AgentAwayError(Exception):
    """The agent can't be reached, or stopped in the middle. The same work can go to it again."""


class AgentClient:
    def __init__(self, transport: httpx2.BaseTransport | None = None) -> None:
        # The agent says something every few seconds, also if nothing is new.
        limits = httpx2.Timeout(3 * ALIVE_EVERY, connect=CONNECTS_WITHIN)
        # An address of a proxy in the environment must not get these words.
        self._http = httpx2.Client(base_url=ADDRESS, transport=transport, timeout=limits, trust_env=False)
        self.has_failed = False  # A call got no answer, whoever made it. `AgentLink` looks at it, and takes it back.

    def do(self, work: Work, hear: Callable[[Event], object]) -> End:
        """Hand over some work, or ask again for one that the agent has. `hear` gets each event at once, also the end."""
        content = work.model_dump_json()
        try:
            with self._http.stream("POST", "/work", content=content) as response:
                response.raise_for_status()
                for line in response.iter_lines():
                    event = EVENT.validate_json(line)
                    hear(event)
                    if isinstance(event, End):
                        return event
        except httpx2.HTTPError as error:
            self.has_failed = True
            raise AgentAwayError(type(error).__name__) from None  # The text of an error can quote the work.
        self.has_failed = True
        raise AgentAwayError("the stream has no end")

    def forget(self, work: str) -> None:
        """The end of this work is on the bot's disk."""
        self._call("DELETE", f"/work/{work}")

    def stop(self, work: str) -> None:
        self._call("POST", f"/work/{work}/stop")

    def answer(self, work: str, answer: Answer) -> bool:
        """To an event that Claude waits for. False if nobody waits for it any more. It can go there twice."""
        its = self._call("POST", f"/work/{work}/answer", content=answer.model_dump_json())
        return its.status_code != GONE

    def give_memory(self, known: Known) -> Took:
        """After it, the agent has a memory: this one, or the one that it had."""
        return Took(self._call("PUT", "/memory", content=known.model_dump_json()).status_code)

    def memory(self) -> Memory:
        return Memory.model_validate_json(self._call("GET", "/memory").content)

    def give_file(self, chat: int, message: int, given: FileGiven, content: bytes) -> FileOpened:
        body = given.model_dump_json().encode() + b"\n" + content
        return FileOpened.model_validate_json(
            self._call("PUT", f"/files/{chat}/{message}", content=body, timeout=OPENS_WITHIN).content
        )

    def forget_file(self, chat: int, message: int) -> None:
        self._call("DELETE", f"/files/{chat}/{message}", timeout=OPENS_WITHIN)

    def is_there(self) -> bool:
        """Ask it now. The loop waits for this too."""
        try:
            self._call("GET", "/settings", timeout=CHOOSES_WITHIN)
        except AgentAwayError:
            return False
        return True

    def choices(self) -> Choices:
        """The settings, and what can be chosen."""
        return self._choices("GET")

    def choose(self, settings: Settings) -> Choices:
        return self._choices("PUT", content=settings.model_dump_json())

    def _choices(self, method: str, **more: Any) -> Choices:
        return Choices.model_validate_json(self._call(method, "/settings", timeout=CHOOSES_WITHIN, **more).content)

    def _call(self, method: str, path: str, **more: Any) -> httpx2.Response:
        try:
            response = self._http.request(method, path, **more)
            return response if response.status_code == GONE else response.raise_for_status()
        except httpx2.HTTPError as error:
            self.has_failed = True
            raise AgentAwayError(type(error).__name__) from None
