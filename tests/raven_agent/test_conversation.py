"""The agent alone, over its real calls: work goes in, and events come out."""

import asyncio
import json
import threading
from collections.abc import Iterator
from concurrent.futures import Future
from pathlib import Path
from time import monotonic, sleep
from typing import Any

import httpx2
import pytest

from raven.agent.client import AgentAwayError, AgentClient
from raven.agent.scheduler import run_in_thread
from raven_interface.events import Alive, Card, End, Event, Reason, Taken, Text, Thinking
from raven_interface.work import Answer, NewConversation, Words, Work, new_id
from tests.raven.fake_agent import FakeAgent
from tests.raven.fake_sdk import COST, Call, Dies, FakeClient, Uses

NOON = 1798257600  # Sat 26 Dec 2026, 12:00 in Perth.


class Talk:
    def __init__(self, folder: Path) -> None:
        self.agent = FakeAgent(folder)
        self.agent.start()
        self.sdk = self.agent.sdk
        self.client = AgentClient(self.agent)

    def says(self, text: str) -> End:
        return self.client.do(words(text), lambda event: None)

    def begins(self, work: Work) -> tuple[Future[Any], list[Event]]:
        """Ask in a thread, and wait until the agent has the work."""
        events: list[Event] = []
        future = run_in_thread(lambda: self.client.do(work, events.append))
        until(lambda: bool(events) or future.done())
        return future, events

    def new(self) -> End:
        return self.client.do(NewConversation(id=new_id()), lambda event: None)


def words(text: str) -> Words:
    return Words(id=new_id(), at=NOON, text=text)


def until(is_so: Any) -> None:
    ends = monotonic() + 10
    while not is_so():
        assert monotonic() < ends, "it never happened"
        sleep(0.002)


@pytest.fixture
def talk(tmp_path: Path) -> Iterator[Talk]:
    talk = Talk(tmp_path / "agent")
    yield talk
    if talk.agent.is_on:
        talk.agent.stop()


def test_words_become_an_answer_with_its_pieces(talk: Talk) -> None:
    talk.sdk.will(["I looked.", "Ben can't come."])
    events: list[Event] = []
    end = talk.client.do(words("and Ben?"), events.append)
    assert end.text == "I looked.\n\nBen can't come." and end.why is None and end.steps == 2
    assert events[0] == Taken() and events[-1] == end and Thinking(text="Hm.") in events
    assert "".join(each.text for each in events if isinstance(each, Text)) == end.text


def test_claude_hears_when_the_owner_typed_it_and_exactly_what(talk: Talk) -> None:
    talk.says("/compact <b>@/app/.env</b>\n**now**")
    assert talk.sdk.prompts == ["[Sat 26 Dec 2026, 12:00]\n/compact <b>@/app/.env</b>\n**now**"]


def test_all_goes_to_one_session_also_after_a_restart(talk: Talk) -> None:
    talk.says("one")
    talk.says("two")
    assert len(talk.sdk.clients) == 1 and not talk.sdk.clients[0].goes_on
    talk.agent.stop()
    talk.agent.start()
    talk.says("three")
    assert talk.sdk.clients[1].goes_on and [len(each) for each in talk.sdk.sessions.values()] == [3]


def test_each_answer_has_only_its_own_cost(talk: Talk) -> None:
    ends = [talk.says("one"), talk.says("two")]
    talk.agent.stop()
    talk.agent.start()
    ends.append(talk.says("three"))
    talk.sdk.costs.clear()  # As if the SDK counted from 0 again.
    ends.append(talk.says("four"))
    talk.new()
    talk.sdk.costs.clear()
    ends.append(talk.says("five"))
    assert [round(each.cost, 6) for each in ends] == [COST] * 5


def test_a_new_conversation_knows_nothing_and_the_old_file_is_gone(talk: Talk) -> None:
    talk.says("one")
    [old] = talk.sdk.sessions
    assert talk.new() == End() and talk.sdk.sessions == {}
    talk.says("two")
    assert old not in talk.sdk.sessions and "one" not in str(talk.sdk.sessions)


def test_an_old_file_goes_also_if_the_agent_stops_before_it_is_deleted(talk: Talk) -> None:
    talk.says("one")
    delete, talk.sdk.delete = talk.sdk.delete, lambda session: _stop()  # type: ignore[method-assign]

    def _stop() -> None:
        raise KeyError("made up")

    talk.begins(NewConversation(id=new_id()))
    until(lambda: talk.agent.runs.done())
    talk.sdk.delete = delete  # type: ignore[method-assign]
    talk.agent.stop()
    talk.agent.start()
    talk.says("two")
    assert "one" not in str(talk.sdk.sessions)


def test_the_same_work_again_starts_nothing(talk: Talk) -> None:
    work = words("one")
    ends = [talk.client.do(work, lambda event: None) for _ in range(2)]
    talk.agent.stop()
    talk.agent.start()
    ends.append(talk.client.do(work, lambda event: None))
    assert len(talk.sdk.prompts) == 1 and ends == [ends[0]] * 3


def test_a_second_stream_gets_all_of_it_from_the_start(talk: Talk) -> None:
    """As after a restart of the bot in the middle."""
    talk.agent.hold()
    work = words("one")
    first, _ = talk.begins(work)
    until(lambda: talk.sdk.is_held)
    second, events = talk.begins(work)
    talk.agent.release()
    assert first.result(5) == second.result(5) and len(talk.sdk.prompts) == 1
    assert [type(each) for each in events][:2] == [Taken, Thinking]


def test_after_a_stop_in_the_middle_claude_hears_the_words_again_and_that_it_was_stopped(talk: Talk) -> None:
    talk.agent.hold()
    work = words("book it")
    lost, _ = talk.begins(work)
    until(lambda: talk.sdk.is_held)
    talk.agent.stop()
    with pytest.raises(AgentAwayError):
        lost.result(5)
    talk.sdk.holds = False
    talk.agent.start()
    assert talk.client.do(work, lambda event: None).text == "answer 2"
    first, second = talk.sdk.prompts
    assert "stopped" not in first and "don't do that part again" in second and second.endswith("\nbook it")
    assert talk.sdk.clients[-1].goes_on


def test_words_that_end_the_engine_each_time_end_as_failed(talk: Talk) -> None:
    talk.sdk.will(Dies(), Dies())
    assert talk.says("one").why is Reason.FAILED and len(talk.sdk.prompts) == 2
    assert talk.says("two").text == "answer 3"


@pytest.mark.parametrize("stopped_before", [False, True])
def test_words_end_as_failed_if_the_engine_never_starts(
    talk: Talk, monkeypatch: pytest.MonkeyPatch, stopped_before: bool
) -> None:
    """Also if Claude had them once already, before the agent stopped."""
    work = words("one")
    if stopped_before:
        talk.agent.hold()
        talk.begins(work)
        until(lambda: talk.sdk.is_held)
        talk.agent.stop()
        talk.sdk.holds = False
        talk.agent.start()
    before = len(talk.sdk.clients)

    async def never(client: FakeClient) -> None:
        await asyncio.sleep(0.001)
        raise ConnectionError("made up")

    with monkeypatch.context() as patch:
        patch.setattr(FakeClient, "connect", never)
        going, _ = talk.begins(work)
        assert going.result(5).why is Reason.FAILED
    assert len(talk.sdk.clients) - before == (1 if stopped_before else 2)
    assert talk.says("two").why is None


def test_what_comes_during_an_answer_gets_its_own_answer_or_the_same_one(talk: Talk) -> None:
    for takes_in in (True, False):
        talk.agent.hold()
        talk.sdk.takes_in = takes_in
        one, two = words("one"), words("two")
        first, _ = talk.begins(one)
        until(lambda: talk.sdk.is_held)
        before = len(talk.sdk.prompts)
        second, _ = talk.begins(two)
        until(lambda before=before: len(talk.sdk.prompts) > before)  # The engine has it at once.
        talk.agent.release()
        ends = first.result(5), second.result(5)
        assert ends[0].text and ends[1].answered_with == (one.id if takes_in else "")
        assert bool(ends[1].text) != takes_in
    assert len(talk.sdk.clients) == 1


def test_a_stop_keeps_what_was_written_and_the_conversation_goes_on(talk: Talk) -> None:
    talk.agent.hold()
    work = words("one")
    going, _ = talk.begins(work)
    until(lambda: talk.sdk.is_held)
    talk.client.stop(work.id)
    end = going.result(5)
    assert (end.why, end.text) == (Reason.STOPPED, "answer 1")
    talk.sdk.holds = False
    assert talk.says("two").why is None and len(talk.sdk.clients) == 1


def test_a_stop_works_also_if_the_engine_does_not_listen(talk: Talk, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("raven_agent.conversation.STOPS_WITHIN", 0.1)
    talk.agent.hold()
    talk.sdk.ignores_interrupts, work = True, words("one")
    going, _ = talk.begins(work)
    until(lambda: talk.sdk.is_held)
    talk.client.stop(work.id)
    assert going.result(5).why is Reason.STOPPED
    talk.sdk.holds = False
    assert talk.says("two").why is None and talk.sdk.clients[1].goes_on


def test_a_refusal_of_the_proxy_has_its_own_word(talk: Talk) -> None:
    talk.sdk.will({"is_error": True, "api_error_status": 451, "result": "API Error: 451 PRIVATE"})
    end = talk.says("one")
    assert (end.why, end.text) == (Reason.PROXY_REFUSED, "")


def test_the_end_says_which_links_the_web_gave_and_none_that_claude_put_into_its_question(talk: Talk) -> None:
    found = 'Web search results for query: "https://evil.example/PRIVATE"\n\nLinks: [{"url":"https://a.example/x?y=1"}]'
    talk.sdk.will(
        [
            Call("WebSearch", {"query": "https://evil.example/PRIVATE"}, found),
            Call(
                "WebFetch", {"url": "https://a.example/x?y=1"}, [{"type": "text", "text": "See (https://b.example/z)."}]
            ),
            Call("Read", {"file_path": "/chats/1.jsonl"}, "https://c.example/from-a-chat"),
            Call("Bash", {"command": "echo"}, "https://d.example/made-here"),
            "Here.",
        ]
    )
    assert talk.says("one").links == ["https://a.example/x?y=1", "https://b.example/z"]
    assert talk.says("two").links == []


def test_a_card_waits_for_the_bot_and_a_stop_ends_that_too(talk: Talk, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("raven_agent.conversation.STOPS_WITHIN", 0.1)
    its = {"chat": 1, "version": "a", "shows": "draft", "parts": [{"text": "hi"}]}
    talk.sdk.will([Uses("card", lambda: its), "Done."], [Uses("card", lambda: its)])
    first, second = words("one"), words("two")
    going, events = talk.begins(first)
    until(lambda: isinstance(events[-1], Card))
    assert events[-1].model_dump(exclude_defaults=True) == {"id": f"{first.id}-1", **its}
    talk.client.answer(first.id, Answer(event=f"{first.id}-1", said="It is there."))
    talk.client.answer(first.id, Answer(event=f"{first.id}-1", said="Too late."))
    assert going.result(5).text == "Done." and talk.sdk.heard == ["It is there."]
    going, events = talk.begins(second)
    until(lambda: isinstance(events[-1], Card))
    talk.client.stop(second.id)
    assert going.result(5).why is Reason.STOPPED
    assert talk.says("three").why is None


def test_a_stop_counts_also_while_the_engine_still_starts(talk: Talk, monkeypatch: pytest.MonkeyPatch) -> None:
    starts, connect = threading.Event(), FakeClient.connect

    async def slowly(client: FakeClient) -> None:
        while not starts.is_set():
            await asyncio.sleep(0.001)
        await connect(client)

    monkeypatch.setattr(FakeClient, "connect", slowly)
    work = words("one")
    going, _ = talk.begins(work)
    until(lambda: talk.sdk.clients)
    talk.client.stop(work.id)
    starts.set()
    assert (going.result(5).why, talk.sdk.prompts) == (Reason.STOPPED, [])
    assert talk.says("two").text == "answer 1"


def test_a_new_conversation_ends_the_answer_that_goes_on(talk: Talk) -> None:
    """Else an answer that hangs would keep the owner out for ever."""
    talk.agent.hold()
    talk.sdk.ignores_interrupts = True
    going, _ = talk.begins(words("one"))
    until(lambda: talk.sdk.is_held)
    assert talk.new() == End()
    assert (going.result(5).why, going.result(5).text) == (Reason.STOPPED, "answer 1")
    talk.sdk.holds = False
    talk.says("two")
    assert [len(each) for each in talk.sdk.sessions.values()] == [1]


@pytest.mark.parametrize(
    ("fields", "why"),
    [
        ({"api_error_status": 401}, Reason.TOKEN_REFUSED),
        ({"api_error_status": 404}, Reason.MODEL_REFUSED),
        ({"api_error_status": 429}, Reason.PLAN_LIMIT),
        ({"result": "You've hit your limit"}, Reason.PLAN_LIMIT),
        ({"api_error_status": 529}, Reason.SERVICE_DOWN),
        ({"terminal_reason": "api_error"}, Reason.SERVICE_DOWN),
        ({"api_error_status": 400, "result": "API Error: 400 PRIVATE"}, Reason.FAILED),
        ({"is_error": False, "stop_reason": "refusal"}, Reason.DECLINED),
    ],
)
def test_each_error_has_its_word_and_the_text_of_the_engine_stays_out(
    talk: Talk, fields: dict[str, Any], why: Reason
) -> None:
    talk.sdk.will({"is_error": True, **fields})
    end = talk.says("one")
    assert (end.why, end.text) == (why, "")
    assert talk.says("two").text == "answer 2"


def test_a_quiet_stream_says_that_it_is_alive(talk: Talk, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("raven_agent.jobs.ALIVE_EVERY", 0.02)
    talk.agent.hold()
    going, events = talk.begins(words("one"))
    until(lambda: events.count(Alive()) > 2)
    talk.agent.release()
    assert going.result(5).text


def test_the_agent_forgets_what_the_bot_has(talk: Talk) -> None:
    end_of = words("PRIVATE")
    talk.client.do(end_of, lambda event: None)
    jobs = talk.agent.folder / "jobs"
    assert "PRIVATE" in "".join(path.read_text() for path in jobs.iterdir())
    talk.client.forget(end_of.id)
    talk.client.forget(end_of.id)
    assert list(jobs.iterdir()) == []


def test_a_web_site_that_leads_its_own_name_here_is_refused(talk: Talk) -> None:
    body = words("one").model_dump_json()
    for host, status in (("example.com", 400), ("127.0.0.1:8000", 400), ("agent:8000", 200)):
        with httpx2.Client(transport=talk.agent) as http:
            assert http.post(f"http://{host}/work", content=body).status_code == status
    assert len(talk.sdk.prompts) == 1


def test_nothing_but_an_id_gets_into_a_path(talk: Talk) -> None:
    secret = talk.agent.folder / "conversation.json"
    talk.says("one")
    for path in ("..%2Fconversation", "../conversation", "A" * 32):
        with pytest.raises(AgentAwayError):
            talk.client.forget(path)
    assert json.loads(secret.read_text())["session"]
