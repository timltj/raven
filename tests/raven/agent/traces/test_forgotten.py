"""The thread that sends the traces deletes first what must go, with a made-up MLflow that can fail and be slow. What the app
notes, and when, is in `tests/raven/test_forgotten.py`."""

import json
import time
from collections.abc import Callable, Iterator
from dataclasses import replace
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Thread
from types import SimpleNamespace
from typing import Any

import pytest

from raven.agent.traces import to_mlflow
from raven.agent.traces.forgotten import Forgotten, What, Which
from raven.agent.traces.to_mlflow import ToMlflow
from raven.agent.traces.trace import Feedback, Refused, Trace
from raven.cards.outcomes import Became
from raven.core.events import Why
from tests.raven.agent.traces.test_to_mlflow import made_up

SEARCH, DELETE = "/api/3.0/mlflow/traces/search", "/api/3.0/mlflow/traces/delete-traces"


def from_now(forgotten: Forgotten, *chats: str) -> Trace:
    """From a run that starts now."""
    return replace(made_up(), as_of=forgotten.number, chats=chats or ("d4e5f6",))


class Server:
    """It has some traces for each search, and says which requests came."""

    def __init__(self) -> None:
        self.asked: list[tuple[str, Any]] = []
        self.left: dict[str, int] = {}  # By the filter: how many traces it finds.
        self.fails = ""  # The path that gives an error.
        self.deletes = True
        self.slow = 0.0  # Seconds that it takes for a new trace.
        its = self

        class Answers(BaseHTTPRequestHandler):
            def do_GET(self) -> None:
                self.answer({"experiment": {"experiment_id": "1", "name": "Raven", "lifecycle_stage": "active"}})

            def do_POST(self) -> None:
                body = self.rfile.read(int(self.headers.get("content-length", 0)))
                asked: Any = json.loads(body) if self.headers.get("content-type") == "application/json" else None
                its.asked.append((self.path, asked))
                if self.path == its.fails:
                    self.send_error(500)
                elif self.path.endswith("experiments/search"):
                    self.answer({"experiments": [{"experiment_id": "1"}]})
                elif self.path == SEARCH:
                    here = min(its.left.get(asked.get("filter", ""), 0), asked["max_results"])
                    self.answer({"traces": [{"trace_id": f"{asked.get('filter', '')}/{at}"} for at in range(here)]})
                elif self.path == DELETE:
                    ids = asked["request_ids"]
                    if its.deletes:
                        its.left[ids[0].rpartition("/")[0]] -= len(ids)
                    self.answer({"traces_deleted": len(ids) if its.deletes else 0})
                else:
                    time.sleep(its.slow)
                    self.do_GET()

            def answer(self, what: Any) -> None:
                text = json.dumps(what).encode()
                self.send_response(200)
                self.send_header("content-length", str(len(text)))
                self.end_headers()
                self.wfile.write(text)

            def log_message(self, *_: object) -> None:
                pass

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Answers)
        self.address = f"http://127.0.0.1:{self.server.server_port}"
        Thread(target=self.server.serve_forever, daemon=True).start()

    @property
    def paths(self) -> list[str]:
        return [path for path, _ in self.asked]

    def got_a_trace(self) -> bool:
        return "/api/3.0/mlflow/traces" in self.paths


@pytest.fixture
def server() -> Iterator[Server]:
    its = Server()
    yield its
    its.server.shutdown()
    its.server.server_close()


@pytest.fixture
def forgotten(tmp_path: Path) -> Forgotten:
    its = Forgotten(tmp_path / "traces.json", lambda chat: f"code{chat}", is_on=True)
    its.delete(lambda _: None)  # The one of the first start.
    return its


def until(happens: Callable[[], bool]) -> None:
    end = time.monotonic() + 20
    while not happens():
        assert time.monotonic() < end
        time.sleep(0.02)


def test_it_deletes_at_once_and_before_the_next_trace(server: Server, forgotten: Forgotten) -> None:
    traces = ToMlflow(server.address)
    traces.obey(forgotten)
    server.left = {"tags.chats LIKE '%code7%'": 230, "tags.chats = 'all'": 1, "tags.chats IS NULL": 1}
    forgotten.chat(7)
    until(lambda: not forgotten.waits)
    assert set(server.left.values()) == {0} and not server.got_a_trace()  # More than one page of them.
    server.left["tags.chats = 'all'"] = 1
    forgotten.chat(7)
    traces(from_now(forgotten))
    traces.finish()
    last = len(server.paths) - 1 - server.paths[::-1].index(DELETE)
    assert last < server.paths.index("/api/3.0/mlflow/traces")


@pytest.mark.parametrize("wrong", ["it fails", "it deletes nothing"])
def test_no_new_trace_comes_before_the_old_ones_are_gone(server: Server, forgotten: Forgotten, wrong: str) -> None:
    if wrong == "it fails":
        server.fails = DELETE
    else:
        server.deletes = False
    server.left = {"tags.chats LIKE '%code7%'": 1}
    forgotten.chat(7)
    traces = ToMlflow(server.address)
    traces.obey(forgotten)
    traces(from_now(forgotten))
    traces.finish()
    assert forgotten.waits and DELETE in server.paths and not server.got_a_trace()
    server.fails, server.deletes = "", True
    traces(from_now(forgotten))
    traces.finish()
    assert not forgotten.waits and server.got_a_trace()


def test_it_tries_again_by_itself(server: Server, forgotten: Forgotten, monkeypatch: pytest.MonkeyPatch) -> None:
    """Also if no new trace comes."""
    monkeypatch.setattr(to_mlflow, "AGAIN", 0.1)
    server.fails, server.left = DELETE, {"tags.chats LIKE '%code7%'": 1}
    forgotten.chat(7)
    ToMlflow(server.address).obey(forgotten)
    until(lambda: DELETE in server.paths)
    assert forgotten.waits
    server.fails = ""
    until(lambda: not forgotten.waits)


def test_a_trace_that_mlflow_may_still_write_down_goes_too(
    server: Server, forgotten: Forgotten, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The app gave up on it, and MLflow didn't. So what was noted stays noted for a while."""
    monkeypatch.setattr(to_mlflow, "SECONDS", 0.3)
    monkeypatch.setattr(to_mlflow, "LATE", 2.0)
    monkeypatch.setattr(to_mlflow, "AGAIN", 0.1)
    traces = ToMlflow(server.address)
    traces.obey(forgotten)
    server.slow = 0.5
    traces(from_now(forgotten))
    until(server.got_a_trace)
    forgotten.chat(7)
    traces.finish()
    assert forgotten.waits
    server.left = {"tags.chats LIKE '%code7%'": 1}  # It arrives only now.
    until(lambda: not forgotten.waits)
    assert server.left == {"tags.chats LIKE '%code7%'": 0}


def test_what_was_sent_right_before_a_start_can_still_come(
    server: Server, forgotten: Forgotten, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The app doesn't know any more if it gave up on a trace before it stopped."""
    monkeypatch.setattr(to_mlflow, "LATE", 1.5)
    monkeypatch.setattr(to_mlflow, "AGAIN", 0.1)
    forgotten.chat(7)
    again = Forgotten(tmp_path / "traces.json", lambda chat: f"code{chat}", is_on=True)
    ToMlflow(server.address).obey(again)
    until(lambda: SEARCH in server.paths)
    time.sleep(0.3)
    assert again.waits
    server.left = {"tags.chats LIKE '%code7%'": 1}
    until(lambda: not again.waits)
    assert server.left == {"tags.chats LIKE '%code7%'": 0}


class OneTrace:
    """In place of the library of MLflow: it finds one trace, and says what was written to it."""

    def __init__(self, finds: Callable[[], object] = lambda: None) -> None:
        self.wrote: list[str] = []
        self.finds = finds
        self.entities = SimpleNamespace(AssessmentSource=lambda **_: None)

    def search_traces(self, **_: object) -> list[SimpleNamespace]:
        self.finds()
        return [SimpleNamespace(info=SimpleNamespace(trace_id="tr-1", tags={}, assessments=[]))]

    def set_trace_tag(self, *_: object) -> None:
        self.wrote.append("tag")

    def log_feedback(self, **_: object) -> None:
        self.wrote.append("feedback")


LATER: list[Refused | Feedback] = [Refused("a1b2c3", Why.UNUSABLE), Feedback("a1b2c3", *Became.SENT.value)]


@pytest.mark.parametrize("new", LATER)
def test_nothing_is_written_to_a_trace_that_must_go(
    server: Server, forgotten: Forgotten, monkeypatch: pytest.MonkeyPatch, new: Refused | Feedback
) -> None:
    """MLflow was slow, so the trace can have arrived after the others were deleted. It is said once that is over."""
    its, traces = OneTrace(), ToMlflow(server.address)
    traces.obey(forgotten)
    traces.finish()
    monkeypatch.setattr(traces, "_connect", lambda: its)
    monkeypatch.setattr(traces, "_slow_at", time.monotonic())
    forgotten.chat(7)
    traces(new)
    traces.finish()
    assert its.wrote == [] and forgotten.waits
    monkeypatch.setattr(traces, "_slow_at", -float("inf"))
    forgotten.wake()
    traces.finish()
    assert len(its.wrote) == 1 and not forgotten.waits


@pytest.mark.parametrize("new", LATER)
def test_nor_if_that_shows_only_while_it_looks_for_the_trace(
    server: Server, forgotten: Forgotten, monkeypatch: pytest.MonkeyPatch, new: Refused | Feedback
) -> None:
    looked: list[bool] = []

    def finds() -> None:
        looked.append(forgotten.waits)
        if len(looked) == 1:
            forgotten.chat(7)

    its, traces = OneTrace(finds), ToMlflow(server.address)
    monkeypatch.setattr(traces, "_connect", lambda: its)
    traces.obey(forgotten)
    traces(new)
    traces.finish()
    # So the first time, nothing was written. The second time came after the deletion.
    assert looked == [False, False] and len(its.wrote) == 1 and not forgotten.waits


@pytest.mark.parametrize("new", LATER)
def test_if_a_deletion_fails_nothing_is_written_to_an_old_trace(
    server: Server, forgotten: Forgotten, monkeypatch: pytest.MonkeyPatch, new: Refused | Feedback
) -> None:
    its, traces = OneTrace(), ToMlflow(server.address)
    monkeypatch.setattr(traces, "_connect", lambda: its)
    server.fails, server.left = DELETE, {"tags.chats LIKE '%code7%'": 1}
    forgotten.chat(7)
    traces.obey(forgotten)
    traces(new)
    traces.finish()
    assert its.wrote == [] and forgotten.waits


def test_the_trace_of_a_failed_run_from_before_a_deletion_never_comes(server: Server, forgotten: Forgotten) -> None:
    """The one of a chat, and one of the conversation, of which nobody knows what it read."""
    traces = ToMlflow(server.address)
    traces.obey(forgotten)
    failed = replace(made_up(), why="timeout", answer=None, as_of=forgotten.number)
    forgotten.chat(7)
    for chats in (("code7",), ("all",)):
        traces(replace(failed, chats=chats))
        traces(Refused(failed.run, Why.UNUSABLE))
    traces.finish()
    assert not server.got_a_trace()
    traces(replace(failed, chats=("code8",)))  # Another chat keeps its own.
    traces.finish()
    assert server.got_a_trace()


class Mlflow(OneTrace):
    """It can be away. Then the app can't even connect."""

    is_on = False

    def connect(self) -> Mlflow:
        if not self.is_on:
            raise OSError
        return self


@pytest.mark.parametrize("what", LATER)
def test_what_is_said_about_a_trace_while_mlflow_is_away_comes_later(
    server: Server, forgotten: Forgotten, monkeypatch: pytest.MonkeyPatch, what: Refused | Feedback
) -> None:
    """By itself, and once."""
    monkeypatch.setattr(to_mlflow, "AGAIN", 0.1)
    its, traces = Mlflow(), ToMlflow(server.address)
    monkeypatch.setattr(traces, "_connect", its.connect)
    traces.obey(forgotten)
    traces(what)
    traces(what)  # A step of the app can come twice.
    traces.finish()
    assert its.wrote == [] and traces.is_away
    its.is_on = True
    until(lambda: its.wrote != [])
    time.sleep(0.3)
    assert len(its.wrote) == 1


def test_what_is_said_later_never_comes_to_a_trace_that_went_meanwhile(
    server: Server, forgotten: Forgotten, monkeypatch: pytest.MonkeyPatch
) -> None:
    """While MLflow is away, something is forgotten too. The deletion comes first, and what it left is all that counts."""
    monkeypatch.setattr(to_mlflow, "AGAIN", 0.1)
    server.fails, server.left = DELETE, {"tags.chats LIKE '%code7%'": 1}
    looked: list[bool] = []
    its, traces = Mlflow(lambda: looked.append(forgotten.waits)), ToMlflow(server.address)
    monkeypatch.setattr(traces, "_connect", its.connect)
    traces.obey(forgotten)
    traces(LATER[1])
    traces.finish()
    forgotten.chat(7)
    its.is_on = True
    until(lambda: server.paths.count(DELETE) > 2)
    assert looked == [] and its.wrote == []
    server.fails = ""
    until(lambda: its.wrote != [])
    assert looked == [False] and server.left == {"tags.chats LIKE '%code7%'": 0}


def test_only_so_much_is_kept_for_later(server: Server, forgotten: Forgotten, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(to_mlflow, "MOST_KEPT", 3)
    monkeypatch.setattr(to_mlflow, "AGAIN", 0.1)
    its, traces = Mlflow(), ToMlflow(server.address)
    monkeypatch.setattr(traces, "_connect", its.connect)
    traces.obey(forgotten)
    for number in range(10):
        traces(Feedback(f"{number:06}", *Became.SENT.value))
    traces.finish()
    its.is_on = True
    until(lambda: len(its.wrote) == 3)
    time.sleep(0.3)
    assert len(its.wrote) == 3


def test_one_that_fails_does_not_hold_up_the_others(
    server: Server, forgotten: Forgotten, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(to_mlflow, "AGAIN", 0.1)
    its, traces = Mlflow(), ToMlflow(server.address)
    its.is_on = True
    monkeypatch.setattr(its, "set_trace_tag", lambda *_: 1 / 0)
    monkeypatch.setattr(traces, "_connect", its.connect)
    traces.obey(forgotten)
    traces(LATER[0])
    traces(LATER[1])
    until(lambda: its.wrote == ["feedback"])


@pytest.mark.parametrize(("what", "chat"), [(What.CHAT, ""), (What.CONVERSATION, "code7"), (What.EVERYTHING, "code7")])
def test_a_chat_without_its_code_never_chooses_all_traces(what: What, chat: str) -> None:
    with pytest.raises(ValueError, match="needs its code"):
        Which(what=what, chat=chat)


def test_a_number_of_another_note_never_counts(forgotten: Forgotten, tmp_path: Path) -> None:
    """Not a lower one, and not a higher one."""
    now = from_now(forgotten)
    assert forgotten.allows(now) and not forgotten.allows(replace(now, as_of=now.as_of + 1))
    other = Forgotten(tmp_path / "other.json", lambda chat: f"code{chat}", is_on=True)
    assert not other.allows(now)


def test_a_deletion_that_is_noted_while_another_one_goes_on_is_not_lost(forgotten: Forgotten) -> None:
    forgotten.chat(7)
    forgotten.delete(lambda _: forgotten.chat(7))
    assert forgotten.waits
    forgotten.delete(lambda _: None)
    assert not forgotten.waits
