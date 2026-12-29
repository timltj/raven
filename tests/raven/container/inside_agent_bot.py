"""Runs in the container of the bot: the real bot from a start to its end, with the real way to the agent, and a made-up
Telegram. Each call is a new start on the same data. It gets steps as JSON, and prints what the owner sees.

    ["writes", <person>, <first name>, <text>]   someone writes to the owner
    ["deletes", <person>, <first name>, <number>]   they delete this message
    ["sends", <person>, <first name>, <kind>, <values>]   they send a file of `made_up_files.py`, such as "video"
    ["looks", <person>]                          the agent loses what they sent, and Claude asks for it
    ["types", <text>]                            the owner types to the bot
    ["taps", <label>]                            they tap the newest button whose label starts like this
    ["waits", <count>]                           until the owner has so many messages of the bot since the start
    ["stops"]                                    the owner taps the stop button of the preview, as soon as there is one
    ["leaves", <seconds>]                        goes on for so long, and then the program is gone, whatever happens then
"""

import json
import os
import sys
import time
from dataclasses import asdict
from pathlib import Path
from typing import Any

from raven.agent.client import AgentClient
from raven.app import Bot
from raven.memory.learning import AgentLearning
from raven.settings import read_settings
from raven.telegram.api import TelegramError
from tests.raven import made_up_files
from tests.raven.container.inside_agent_api import to_try
from tests.raven.fake_mlflow import FakeMlflow
from tests.raven.fake_telegram import OWNER, FakeTelegram

CONNECTION = "conn-owner"
SECONDS = 90
# The clock is the real one, so an evening could begin in the middle of a test, and Raven would learn.
AgentLearning._next_day = lambda self: time.time() + 10**6  # type: ignore[method-assign]


class There:
    def __init__(self) -> None:
        self.telegram = FakeTelegram()
        self.telegram.now = time.time
        self.telegram._id = self._update = int(time.time())  # Higher than at each start before.
        self.log: list[str] = []
        self.mlflow = FakeMlflow()
        self.bot = Bot(
            settings=read_settings(Path("/app/.env"), for_bot=True),
            telegram=self.telegram,
            data=Path("/app/data"),
            me=Path("/app/me"),
            clock=time.time,
            write=self.log.append,
            say=lambda line: None,
            mlflow=self.mlflow,
            client=AgentClient(),
        )
        self.bot.parts.app.change(owner=OWNER, welcome=None)
        if not self.bot.parts.app.now.cleared:  # Else the first `/clear` would go through all numbers from 1 on.
            self.bot.parts.app.change(cleared=self.telegram._id)
        its = {"id": CONNECTION, "user": {"id": OWNER, "first_name": "Theo"}, "user_chat_id": OWNER}
        its |= {"date": 0, "is_enabled": True, "rights": {"can_reply": True}}
        self.telegram.connections[CONNECTION] = its
        self.push("business_connection", its)
        self.go(2)
        for message, shown in list(
            self.telegram.bot_chat.items()
        ):  # What the set-up said, and not an answer that waited.
            if shown["text"].startswith("Connected"):
                self.telegram.owner_deletes(message)

    def push(self, kind: str, body: dict[str, Any]) -> None:
        self._update += 1
        self.telegram.queue.append({"update_id": self._update, kind: body})

    def message(self, chat: int, name: str, text: str) -> dict[str, Any]:
        who = {
            "id": chat,
            "first_name": name,
            "last_name": "Testsurname",
            "username": f"user_of_{name}",
            "is_bot": False,
        }
        its = {"message_id": self.telegram.next_id(), "date": int(time.time()), "text": text, "from": who}
        return {**its, "chat": {**who, "type": "private"}}

    def go(self, seconds: float) -> None:
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            try:
                self.bot.step()
            except TelegramError, OSError:
                pass
            time.sleep(0.05)

    def do(self, what: str, *values: Any) -> None:
        if what == "writes":
            self.push("business_message", {**self.message(*values), "business_connection_id": CONNECTION})
            self.go(0.5)
        elif what == "deletes":
            person, name, number = values
            its = {"chat": self.message(person, name, "")["chat"], "message_ids": [number]}
            self.push("deleted_business_messages", {**its, "business_connection_id": CONNECTION})
        elif what == "sends":
            person, name, kind, given = values
            self.telegram.files["made-up"] = getattr(made_up_files, kind)(*given)
            message = self.message(person, name, "")
            del message["text"]
            its = {"file_id": "made-up", "file_unique_id": "same", "file_name": f"a.{kind}"}
            self.push("business_message", {**message, "document": its, "business_connection_id": CONNECTION})
            self.sent = message["message_id"]
        elif what == "looks":
            [person] = values
            AgentClient().forget_file(person, self.sent)
            words = to_try("mcp__raven__get_file", {"chat": person, "number": self.sent})
            self.push("message", self.message(OWNER, "Theo", words))
        elif what == "types":
            self.push("message", self.message(OWNER, "Theo", *values))
        elif what == "taps":
            self.tap(*values)
            self.go(1)
        elif what == "waits":
            end = time.monotonic() + SECONDS
            while len(self.told) < values[0] and time.monotonic() < end:
                self.go(0.2)
            self.go(1)  # So that the agent can forget it.
        elif what == "stops":
            end = time.monotonic() + SECONDS
            while not self.telegram.live and time.monotonic() < end:
                self.go(0.2)
            self.push("stopped_message_generation", self.telegram.owner_stops())
        else:
            self.go(*values)

    def tap(self, label: str) -> None:
        for number, message in reversed(self.telegram.bot_chat.items()):
            for row in message["markup"].get("inline_keyboard", []):
                for button in row:
                    if button["text"].startswith(label):
                        who, tapped = {"id": OWNER, "first_name": "Theo"}, {"message_id": number}
                        its = {"id": "q", "from": who, "message": tapped, "data": button["callback_data"]}
                        return self.push("callback_query", its)
        raise AssertionError(f"no button {label!r}")

    @property
    def told(self) -> list[str]:
        return [each["text"] for each in self.telegram.bot_chat.values()]


def main() -> None:
    there = There()
    for step in json.loads(sys.argv[1]):
        there.do(*step)
    traces = [asdict(each) for each in there.mlflow.came if each.kind == "conversation"]
    print(json.dumps({"told": there.told, "log": there.log, "traces": traces}), flush=True)
    os._exit(0)  # As a crash: nothing is closed or put in order.


if __name__ == "__main__":
    main()
