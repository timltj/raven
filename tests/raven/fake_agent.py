"""The real agent beside the made-up world: its real calls and streams, but no network, and a made-up SDK behind it."""

import asyncio
import json
import queue
from collections.abc import Callable, Coroutine, Iterator
from contextlib import suppress
from datetime import datetime
from functools import partial
from pathlib import Path
from threading import Thread
from typing import Any, NoReturn
from zoneinfo import ZoneInfo

import httpx2

from raven_agent.conversation import Conversation
from raven_agent.jobs import Jobs
from raven_agent.preferences import Preferences
from raven_agent.server import make_app
from raven_agent.side_sessions.correct import correct
from raven_agent.side_sessions.draft import Cards
from raven_agent.side_sessions.learn import learn
from raven_agent.side_sessions.look import look_at
from raven_agent.side_sessions.session import MOST_AT_ONCE, SideSessions
from raven_agent.side_sessions.work import Handler, SideWork
from raven_agent.skills import Skills
from raven_agent.storage.attachments import Attachments
from raven_agent.storage.memory import MemoryFolder
from raven_interface.settings import AgentSettings
from raven_interface.work import CardFor, Correct, Learn, LookAtStickers, Words, Work
from tests.raven.fake_sdk import FakeSdk

# For these, Claude waits for the bot.
WAITS = tuple(f'"kind":"{each}"'.encode() for each in ("card", "question", "show_stickers", "file_wanted"))
SECONDS = 10  # For anything here. A test that needs more has gone wrong, but the real Claude needs more.


class Crashed(BaseException):
    """The agent is gone at this moment. No part of it may catch this."""


class Line(httpx2.BaseTransport):
    """The network between one start of the bot and the agent. After `cut`, nothing gets through any more."""

    def __init__(self, agent: FakeAgent) -> None:
        self._agent = agent
        self._streams: list[queue.Queue[Any]] = []
        self._is_cut = False

    def cut(self) -> None:
        self._is_cut = True
        for each in [*self._streams]:
            each.put(httpx2.ReadError("made up"))

    def handle_request(self, request: httpx2.Request) -> httpx2.Response:
        if self._is_cut:
            raise httpx2.ConnectError("made up")
        response = self._agent.handle_request(request)
        if isinstance(response.stream, _Stream):
            self._streams.append(response.stream.parts)
        return response


class FakeAgent(httpx2.BaseTransport):
    """`start` and `stop` are those of the container: a stop is a crash, and what is on the disk is there afterwards. As the
    transport of an HTTP client, it is the network between the two."""

    def __init__(self, folder: Path, chats: Path = Path("/made-up")) -> None:
        """`chats` is where the bot writes the history."""
        self.folder = folder
        self.chats = chats
        self.sdk = FakeSdk()
        self.is_on = False
        self.on_part: Callable[[], object] = lambda: None  # Before each part of an answer leaves. See `AgentCrash`.
        self.calls: list[tuple[str, str]] = []
        self._streams: set[queue.Queue[Any]] = set()
        self._begun: set[queue.Queue[Any]] = set()
        self._last: dict[str, queue.Queue[Any]] = {}  # The latest stream of each work.
        self._sent: set[tuple[int, str]] = set()  # The events that Claude waits for, each with its stream.

    def start(self) -> None:
        self.folder.mkdir(exist_ok=True)
        self._loop = asyncio.new_event_loop()
        self._loop.set_exception_handler(lambda *_: None)  # It would tell of each task that crashed.
        self._thread = Thread(target=self._loop.run_forever, daemon=True)
        self._thread.start()
        with suppress(TimeoutError, Crashed):  # It can stop here too.
            self.do(self._start())
            self.is_on = True

    async def _start(self) -> None:
        self.sdk.go_on, self.sdk.sides_go_on = asyncio.Event(), asyncio.Event()
        zone = ZoneInfo("Australia/Perth")
        chosen = Preferences(self.folder / "settings.json", self.sdk.models, Skills(self.folder / "work"))
        self.memory = memory = MemoryFolder(self.folder)
        self.conversation = Conversation(self.folder / "conversation.json", self.sdk, chosen, zone, memory)
        self.attachments = Attachments(self.folder / "files")
        self.sdk.attachments = self.attachments
        settings = AgentSettings("plan", "Theo", "he/him", "Australia/Perth")
        side, now = SideSessions(self.sdk, chosen), lambda: datetime.now(zone)
        cards = Cards(side, settings, chosen, self.chats, memory, self.attachments, now)
        handlers: dict[type[Work], Handler] = {
            CardFor: cards,
            Correct: partial(correct, side, memory, self.chats),
            Learn: partial(learn, side, memory, self.chats),
            LookAtStickers: partial(look_at, side, self.attachments),
        }
        self.side_work = SideWork(self.conversation.take, handlers)
        self.jobs = Jobs(self.folder / "jobs", self.side_work.take)
        self.app = make_app(self.jobs, self.conversation, self.side_work, chosen, memory, self.attachments)
        self.runs = asyncio.create_task(self.conversation.run())
        self._beside = asyncio.create_task(self.side_work.run())

    def crash(self) -> NoReturn:
        """In its loop: it does nothing more, not even what a cancelled task does at its end. The test calls `stop` then."""
        self.is_on = False
        self._loop.stop()
        for each in {*self._streams}:
            each.put(httpx2.ReadError("made up"))
        raise Crashed

    def stop(self) -> None:
        if self.is_on:
            self.is_on = False
            self.do(self._stop())
            self._loop.call_soon_threadsafe(self._loop.stop)
            self._thread.join(SECONDS)
        else:
            self._thread.join(SECONDS)
            self._loop.run_until_complete(self._stop())
        self._loop.close()
        for each in {*self._streams}:
            each.put(httpx2.ReadError("made up"))

    async def _stop(self) -> None:
        others = asyncio.all_tasks() - {asyncio.current_task()}
        for task in others:
            task.cancel()
        await asyncio.gather(*others, return_exceptions=True)
        self.sdk.is_held = False

    @property
    def is_quiet(self) -> bool:
        """An answer is held, or Claude waits for the bot, and the bot has heard all that came until now."""
        if not self.is_on:
            return False
        waits = [
            (work, event)
            for work, job in [*self.jobs._jobs.items()]
            for event, its in [*job._waits.items()]
            if not its.done()
        ]
        is_sent = [(id(self._last.get(work)), event) in self._sent for work, event in waits]
        is_held = self.sdk.is_held or (self.sdk.holds_sides and any(each.goes_on for each in self.sdk.sides))
        if not (all(is_sent) if waits else is_held):
            return False
        try:
            self.do(_some_turns())  # So that the streams pass on what the answer said before it was held.
        except TimeoutError:  # It crashed meanwhile.
            return False
        return not any(each.unfinished_tasks for each in [*self._streams])

    @property
    def in_work(self) -> int:
        """How many pieces of work Claude was asked for, and that have no end yet."""
        jobs = self.jobs._jobs.values() if hasattr(self, "jobs") else ()
        return sum(bool(job.starts) and not job.is_over for job in jobs)

    def do[T](self, work: Coroutine[Any, Any, T]) -> T:
        """Do something in the loop of the agent."""
        its = asyncio.run_coroutine_threadsafe(work, self._loop)
        for _ in range(SECONDS * 10):
            with suppress(TimeoutError):
                return its.result(0.1)
            if not self._thread.is_alive():
                break
        raise TimeoutError

    def hold(self) -> None:
        """From now on, an answer begins and doesn't end."""
        self.sdk.holds = True
        self.sdk.go_on.clear()

    @property
    def holds_sides(self) -> bool:
        return self.sdk.holds_sides

    @property
    def sides_are_held(self) -> bool:
        """Every side session that was asked for has begun, as far as there is a place, and none of them ends now."""
        jobs = {**self.jobs._jobs}
        if not self.holds_sides or not self._last.keys() <= jobs.keys():  # One call isn't through yet.
            return False
        asked = [job for job in jobs.values() if not job.is_over and not isinstance(job.work, Words)]
        return sum(each.goes_on for each in self.sdk.sides) >= min(MOST_AT_ONCE, len(asked))

    def hold_sides(self) -> None:
        """From now on, a side session begins and doesn't end."""
        self.sdk.holds_sides = True
        self.sdk.sides_go_on.clear()

    def release_sides(self) -> None:
        async def go_on() -> None:
            self.sdk.holds_sides = False
            self.sdk.sides_go_on.set()

        self.do(go_on())

    def release(self) -> None:
        """An answer that is held goes on, and all later ones."""

        async def go_on() -> None:
            self.sdk.holds = False
            self.sdk.go_on.set()

        self.do(go_on())

    # --- the network ---

    def handle_request(self, request: httpx2.Request) -> httpx2.Response:
        parts: queue.Queue[Any] = queue.Queue()
        body = request.read()
        self._streams.add(parts)
        if not self.is_on:  # Only now: a crash ends all streams that are there.
            self._streams.discard(parts)
            raise httpx2.ConnectError("made up")
        self.calls.append((request.method, request.url.path))
        if request.url.path == "/work":
            self._last[json.loads(body)["id"]] = parts
        elif request.method == "DELETE":
            self._last.pop(request.url.path.removeprefix("/work/"), None)
        asyncio.run_coroutine_threadsafe(self._answer(request, body, self._into(parts)), self._loop)
        try:
            status = self.next(parts)
        except httpx2.HTTPError:
            self.close_stream(parts)
            raise
        return httpx2.Response(status, stream=_Stream(parts, self))

    def _into(self, parts: queue.Queue[Any]) -> Callable[[Any], object]:
        def put(part: Any) -> None:
            if not self.is_on:
                raise Crashed
            self.on_part()
            parts.put(part)
            if isinstance(part, bytes) and any(kind in part for kind in WAITS):
                self._sent.add((id(parts), json.loads(part)["id"]))

        return put

    def next(self, parts: queue.Queue[Any]) -> Any:
        if parts in self._begun:  # The bot has done all with the part before.
            parts.task_done()
        self._begun.add(parts)
        part = parts.get(timeout=SECONDS)
        if isinstance(part, BaseException):
            raise part
        return part

    def close_stream(self, parts: queue.Queue[Any]) -> None:
        self._streams.discard(parts)

    async def _answer(self, request: httpx2.Request, body: bytes, put: Callable[[Any], object]) -> None:
        path = request.url.path
        scope = {
            "type": "http",
            "method": request.method,
            "path": path,
            "raw_path": path.encode(),
            "root_path": "",
            "query_string": b"",
            "headers": [(name.lower(), value) for name, value in request.headers.raw],
            "asgi": {"version": "3.0", "spec_version": "2.3"},
        }
        given = [{"type": "http.request", "body": body, "more_body": False}]

        async def receive() -> dict[str, Any]:
            return given.pop() if given else await asyncio.Event().wait() and {}

        async def send(message: dict[str, Any]) -> None:
            put(message["status"] if "status" in message else message.get("body", b""))
            if message["type"] == "http.response.body" and not message.get("more_body"):
                put(None)

        try:
            await self.app(scope, receive, send)  # type: ignore[arg-type]
        except asyncio.CancelledError:
            put(httpx2.ReadError("made up"))
        except Exception as error:
            put(httpx2.ReadError(type(error).__name__))


async def _some_turns() -> None:
    for _ in range(50):
        await asyncio.sleep(0)


class _Stream(httpx2.SyncByteStream):
    def __init__(self, parts: queue.Queue[Any], agent: FakeAgent) -> None:
        self.parts = parts
        self._agent = agent

    def __iter__(self) -> Iterator[bytes]:
        while (part := self._agent.next(self.parts)) is not None:
            yield part

    def close(self) -> None:
        self._agent.close_stream(self.parts)
