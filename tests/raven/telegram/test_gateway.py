"""No call can write to a person without an approval from a tap. Every call goes through the gateway, so this is about all of
the app."""

import re
from pathlib import Path
from typing import Any

import pytest

import raven
from raven.agent.client import ADDRESS
from raven.core import events as E
from raven.core.log import Log
from raven.telegram.api import Gateway, TelegramUnknown, WritesToPeople
from raven.telegram.styled import plain
from tests.raven.fake_telegram import OWNER, FakeTelegram
from tests.raven.world import CONNECTION, MIRA, World

APP = Path(raven.__file__).parent


class Setup:
    def __init__(self, owner: int | None = OWNER) -> None:
        self.telegram = FakeTelegram()
        self.lines: list[str] = []
        self.gateway = Gateway(self.telegram, lambda: owner, Log(self.lines.append, lambda: 0.0, "key"))


@pytest.mark.parametrize(
    ("method", "params"),
    [
        ("sendMessage", {"business_connection_id": CONNECTION, "chat_id": MIRA, "text": "HUSH"}),
        ("sendMessage", {"business_connection_id": CONNECTION, "chat_id": OWNER, "text": "HUSH"}),
        ("sendMessage", {"business_connection_id": None, "chat_id": OWNER, "text": "HUSH"}),
        ("sendMessage", {"chat_id": MIRA, "text": "HUSH"}),
        ("sendMessage", {"chat_id": str(MIRA), "text": "HUSH"}),
        ("sendMessage", {"chat_id": "@mira", "text": "HUSH"}),
        ("sendMessage", {"chat_id": None, "text": "HUSH"}),
        ("sendSticker", {"business_connection_id": CONNECTION, "chat_id": MIRA, "sticker": "x"}),
        ("readBusinessMessage", {"business_connection_id": CONNECTION, "chat_id": MIRA, "message_id": 1}),
        ("setMessageReaction", {"chat_id": MIRA, "message_id": 1, "reaction": []}),
        ("deleteBusinessMessages", {"business_connection_id": CONNECTION, "message_ids": [1]}),
        ("setBusinessAccountName", {"business_connection_id": CONNECTION, "first_name": "HUSH"}),
        ("aMethodOfNextYear", {"business_connection_id": CONNECTION}),
    ],
)
def test_a_call_that_could_write_to_a_person_never_leaves(method: str, params: dict[str, Any]) -> None:
    setup = Setup()
    with pytest.raises(WritesToPeople) as refused:
        setup.gateway.call(method, **params)
    assert setup.telegram.calls == [] and "HUSH" not in str(refused.value)
    assert setup.lines[0].split()[2:5] == ["ERROR", f"[{E.WRITE_REFUSED.code}]", E.WRITE_REFUSED.name]


TO_MIRA = {"business_connection_id": CONNECTION, "chat_id": MIRA}
ONE = ("sendMessage", {**TO_MIRA, "text": "one"})
TWO = ("sendSticker", {**TO_MIRA, "sticker": "two"})


class Passed:
    """Behind the gateway. It takes every call."""

    def __init__(self) -> None:
        self.calls: list[tuple[str, dict[str, Any]]] = []

    def call(self, method: str, **params: Any) -> Any:
        self.calls.append((method, params))
        raise TelegramUnknown("lost")

    def download(self, file: str, most: int, seconds: float) -> bytes:
        raise TelegramUnknown("lost")


def gateway() -> tuple[Gateway, Passed]:
    telegram = Passed()
    return Gateway(telegram, lambda: OWNER, Log(lambda line: None, lambda: 0.0, "key")), telegram


def test_an_approval_is_for_exactly_its_calls_each_one_once_also_if_the_answer_is_lost() -> None:
    door, telegram = gateway()
    with door.approval(MIRA, [ONE, TWO]):
        for method, params in (ONE, TWO):
            with pytest.raises(TelegramUnknown):
                door.call(method, **params)
            with pytest.raises(WritesToPeople):
                door.call(method, **params)
    assert telegram.calls == [ONE, TWO]


@pytest.mark.parametrize(
    "other",
    [
        ("sendMessage", {**TO_MIRA, "text": "HUSH"}),
        ("sendMessage", {**TO_MIRA, "text": "one", "reply_parameters": {"message_id": 1}}),
        ("sendMessage", {**TO_MIRA, "chat_id": 2002, "text": "one"}),
        ("sendMessage", {**TO_MIRA, "business_connection_id": "conn-else", "text": "one"}),
        ("sendMessage", {"chat_id": MIRA, "text": "one"}),
        ("sendPhoto", {**TO_MIRA, "text": "one"}),
        TWO,  # It is on the approval, but not the next one.
    ],
)
def test_an_approval_lets_nothing_else_through(other: tuple[str, dict[str, Any]]) -> None:
    door, telegram = gateway()
    with door.approval(MIRA, [ONE, TWO]), pytest.raises(WritesToPeople):
        door.call(other[0], **other[1])
    assert telegram.calls == []


def test_what_is_left_of_an_approval_is_void_after_it() -> None:
    door, telegram = gateway()
    with pytest.raises(ZeroDivisionError), door.approval(MIRA, [ONE]):
        raise ZeroDivisionError
    with pytest.raises(WritesToPeople):
        door.call(ONE[0], **ONE[1])
    assert telegram.calls == []


@pytest.mark.parametrize(
    "call",
    [
        ("sendMessage", {**TO_MIRA, "chat_id": 2002, "text": "one"}),
        ("sendMessage", {"text": "one"}),
        ("deleteBusinessMessages", {**TO_MIRA}),
    ],
)
def test_there_is_no_permit_for_another_chat_or_another_method(call: tuple[str, dict[str, Any]]) -> None:
    door, _ = gateway()
    with pytest.raises(WritesToPeople), door.approval(MIRA, [ONE, call]):
        raise AssertionError("it must not come this far")


def test_only_send_can_ask_for_an_approval_and_only_a_button_starts_it() -> None:
    sources = {str(path.relative_to(APP)): path.read_text() for path in APP.rglob("*.py")}
    assert {name for name, text in sources.items() if ".approval(" in text} == {"cards/send.py"}
    assert sources["cards/send.py"].count(".approval(") == 1
    uses = {name: re.findall(r".*\bon_send\b.*", text) for name, text in sources.items() if "on_send" in text}
    assert set(uses) == {"cards/send.py", "app.py"} and len(uses["cards/send.py"]) == 1
    assert [line for line in uses["app.py"] if "Button.SEND: send.on_send" not in line] == []


def test_nobody_gets_a_message_before_the_owner_has_paired() -> None:
    with pytest.raises(WritesToPeople):
        Setup(owner=None).gateway.call("sendMessage", chat_id=None, text="hi")


def test_calls_to_the_owner_and_about_the_connection_go_through() -> None:
    setup = Setup()
    setup.telegram.connections[CONNECTION] = {"id": CONNECTION}
    setup.gateway.call("sendMessage", chat_id=OWNER, text="hi")
    setup.gateway.call("getBusinessConnection", business_connection_id=CONNECTION)
    setup.gateway.call("getUpdates", offset=0, timeout=0)
    assert [method for method, _ in setup.telegram.calls] == ["sendMessage", "getBusinessConnection"]


def test_no_part_of_the_app_has_another_way_to_telegram() -> None:
    """Only `cli.py` makes the real client, and only `app.py` makes the gateway around it."""
    sources = {str(path.relative_to(APP)): path.read_text() for path in APP.rglob("*.py")}
    calls_out = {name for name, text in sources.items() if re.search(r"\bhttpx2\b", text)}
    assert calls_out == {"telegram/api.py", "cli.py", "agent/client.py"}
    assert ADDRESS == "http://agent:8000"  # The third one can only call the agent.
    assert {name for name, text in sources.items() if "TelegramClient(" in text} == {"cli.py"}
    loop, wiring = sources["app.py"].split('"""Make the parts')
    assert re.findall(r".*\btelegram\b.*", wiring) == ["    gateway = Gateway(telegram, lambda: app.now.owner, log)"]
    # The loop only hands it over.
    assert re.findall(r".*\btelegram,.*", loop) == [
        "        self.parts = connect(settings, telegram, client, data, me, clock, write, say, run_beside, mlflow)"
    ]
    assert "telegram." not in loop.split("class Bot:")[1]


def test_the_parts_of_the_app_get_the_gateway(world: World) -> None:
    world.expects_bugs = True
    world.bot.parts.app.change(owner=None)
    with pytest.raises(WritesToPeople):
        world.bot.parts.bot_chat.tell(plain("hi"))
