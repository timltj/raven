"""The one main test seam: Telegram updates and a clock go in, Telegram calls and log events come out.

Nothing here waits for real time. Everyone in it is made up.
"""

from collections import Counter
from collections.abc import Callable
from concurrent.futures import Future
from datetime import datetime
from pathlib import Path
from shutil import rmtree
from time import monotonic, sleep
from typing import Any
from zoneinfo import ZoneInfo

from raven.agent.client import AgentClient
from raven.agent.scheduler import run_in_thread
from raven.app import Bot
from raven.settings import Settings, settings_from
from raven.telegram.api import TelegramError
from raven_interface.work import CardFor, Learn, LookAtStickers
from tests.raven.fake_agent import FakeAgent, Line
from tests.raven.fake_claude import FakeClaude, describes
from tests.raven.fake_mlflow import FakeMlflow
from tests.raven.fake_telegram import OWNER, FakeTelegram

LOCAL = ZoneInfo("Australia/Perth")
STRANGER = 6666
MIRA, OWEN, PRIYA = 2001, 2002, 2003
MIRA_TWO = 2044  # She has the same first name as Mira.
CONNECTION = "conn-owner"
SECONDS = 10  # For what happens in another thread. The real Claude needs more.
NEW_STREAM = ("POST", "/work")  # The other calls to the agent are over at once.
PROFILES = {
    MIRA: ("Mira", "Testsurname"),
    OWEN: ("Owen", "Fakename"),
    PRIYA: ("Priya", "Madeup"),
    MIRA_TWO: ("Mira", "Pretend"),
}

Json = dict[str, Any]
Part = tuple[int, str, str, bool]  # A message for a person: the chat, its kind, what is in it, and if it is a reply.


def made_up_settings(**values: str) -> Settings:
    """What is needed, and these settings. Their names are without `RAVEN_`."""
    needed = {
        "TELEGRAM_TOKEN": "12:MADE-UP",
        "CLAUDE_TOKEN": "MADE-UP-TOO",
        "NAME": "Theo",
        "PRONOUNS": "he/him",
        "TIME_ZONE": "Australia/Perth",
    }
    return settings_from("".join(f"RAVEN_{name}={value}\n" for name, value in {**needed, **values}.items()))


class Stopped(BaseException):
    """The app is gone at this moment. No part of it may catch this. See `crash.py`."""


class Harness:
    def __init__(self, folder: Path) -> None:
        self.me = folder / "me"  # As in the folder of the app.
        self.me.mkdir(parents=True)
        (self.me / "voice.md").write_text("VOICE-RULES\n")
        (self.me / "facts.md").write_text("<!-- NOTE-FOR-OWNER -->\nME-FACT\n")
        self.data = folder / "data"
        self.telegram = FakeTelegram()
        self.telegram.now = lambda: self.now
        self.telegram.report = lambda message: self.push("business_message", message)
        self._tapped: Counter[Part] = Counter()  # What the cards showed when the owner tapped Send.
        self.agent = FakeAgent(folder / "agent", self.data / "history")
        self.agent.sdk.looks_with = describes
        self.claude = FakeClaude(self.agent, self.sides_go_on)  # For the cards that come by themselves.
        self.mlflow = FakeMlflow()  # Used only with the setting TRACES, as in `cli.py`.
        self._answers: list[Future[Any]] = []
        self._sides: list[Future[Any]] = []
        self._line: Line | None = None
        self.settings: dict[str, str] = {}  # See `made_up_settings`. They count from the next start.
        self.log: list[str] = []
        self.printed: list[str] = []  # Beside the log: only the pairing code.
        self.profiles = {**PROFILES}  # What each person is called in Telegram. They can change it.
        self.expects_bugs = False  # Otherwise an event about a bug fails the test.
        self._update_id = 0
        self.at("2026-12-26 14:00")
        self.agent.start()
        self.start()

    # --- running ---

    def start(self) -> None:
        """Start the app, or start it again on the same files. With other files, the agent is a new one too."""
        if self.agent.chats != self.data / "history":
            self.new_agent()
        settings = made_up_settings(**self.settings)
        self.bot = Bot(
            settings=settings,
            telegram=self.telegram,
            client=AgentClient(self._new_line()),
            data=self.data,
            me=self.me,
            clock=lambda: self.now,
            write=self.log.append,
            say=self.printed.append,
            run_beside=self._run_beside,
            mlflow=self.mlflow if settings.traces else None,
        )

    def new_agent(self) -> None:
        """An agent that knows nothing yet, also no memory."""
        if self.agent.is_on:
            self.agent.stop()
        rmtree(self.agent.folder)
        self.agent.chats = self.data / "history"
        self.agent.start()

    def _new_line(self) -> Line:
        """The bot of before is gone, so it can neither hear nor say anything more."""
        if self._line:
            self._line.cut()
        self._line = Line(self.agent)
        return self._line

    def _run_beside(self, work: Callable[[], Any]) -> Future[Any]:
        """In another thread. This waits until it is done, but not for an answer of the agent or Telegram that is held."""
        if getattr(work, "args", ())[:1] == ("getUpdates",):
            updates = run_in_thread(work)
            until(lambda: updates.done() or self.telegram.holds)
            return updates
        its = getattr(next(iter(getattr(work, "args", ())), None), "work", None)
        is_side = isinstance(its, CardFor | Learn | LookAtStickers)
        before = self.agent.calls.count(NEW_STREAM)
        future = run_in_thread(work)
        if is_side:
            until(lambda: future.done() or (self.agent.calls.count(NEW_STREAM) > before and self.agent.sides_are_held))
            self._sides.append(future)
            return future
        until(lambda: future.done() or (self.agent.calls.count(NEW_STREAM) > before and self.agent.is_quiet))
        if future.done():  # Such as the answer to a card, and then the one to the owner goes on.
            until(lambda: self.agent.is_quiet or all(each.done() for each in self._answers))
        else:
            self._answers.append(future)
        return future

    def agent_goes_on(self) -> None:
        """The held answers arrive, and all later ones."""
        self.agent.release()
        self._all_arrive()

    def sides_go_on(self) -> None:
        """The same for the side sessions."""
        self.agent.release_sides()
        until(lambda: all(each.done() for each in self._sides))
        self._sides.clear()

    def agent_stops(self) -> None:
        self.agent.stop()
        self._all_arrive()

    def _all_arrive(self) -> None:
        until(lambda: all(each.done() for each in self._answers))
        self._answers.clear()

    def at(self, when: str) -> None:
        self.now = datetime.strptime(when, "%Y-%m-%d %H:%M").replace(tzinfo=LOCAL).timestamp()

    def settle(self) -> None:
        """Give the app enough steps to do everything that is due now."""
        for _ in range(6):
            try:
                self.bot.step()
            except TelegramError, OSError:
                pass
            except Stopped:
                return  # The app is gone until the test starts it again.

    def go(self, when: str) -> None:
        self.at(when)
        self.settle()

    def wait(self, seconds: int) -> None:
        self.now += seconds
        self.settle()

    # --- updates ---

    def push(self, kind: str, body: Json) -> None:
        self._update_id += 1
        self.telegram.queue.append({"update_id": self._update_id, kind: body})

    def connect(self, owner: int = OWNER, connection: str = CONNECTION, enabled: bool = True, **rights: bool) -> None:
        body = {
            "id": connection,
            "user": {"id": owner, "first_name": "Theo", "last_name": "Ownsurname"},
            "user_chat_id": owner,
            "date": int(self.now),
            "is_enabled": enabled,
            "rights": rights,
        }
        self.telegram.connections[connection] = body
        self.push("business_connection", body)

    def message(self, person: int, sender: int, connection: str = CONNECTION, **content: Any) -> Json:
        """The body of a message in the chat with a person."""
        first, last = self.profiles.get(person, ("Someone", "Else"))
        who = (
            {"id": OWNER, "is_bot": False, "first_name": "Theo", "last_name": "Ownsurname"}
            if sender == OWNER
            else {"id": sender, "is_bot": False, "first_name": first, "last_name": last}
        )
        chat = {"id": person, "type": "private", "first_name": first, "last_name": last}
        self.telegram.chats[person] = chat
        return {
            "message_id": self.telegram.next_id(),
            "date": int(self.now),
            "business_connection_id": connection,
            "chat": {**chat},
            "from": who,
            **content,
        }

    def writes(self, person: int, text: str, **extra: Any) -> Json:
        """A person writes to the owner."""
        body = self.message(person, person, text=text, **extra)
        self.telegram.wrote_at[person] = self.now
        self.telegram.newest[person] = body["message_id"]
        self.push("business_message", body)
        return body

    def owner_writes(self, person: int, text: str, **extra: Any) -> Json:
        """The owner writes to a person themselves."""
        body = self.message(person, OWNER, text=text, **extra)
        self.push("business_message", body)
        return body

    def sends_file(self, person: int, content: bytes | BaseException, name: str = "", caption: str = "") -> Json:
        """A person sends a photo, or a file if it has a name."""
        body = self.message(person, person, **self.file(content, name), **({"caption": caption} if caption else {}))
        self.push("business_message", body)
        return body

    def file(self, content: bytes | BaseException, name: str = "") -> Json:
        """The part of a message with a photo, or with a file if it has a name. Telegram has the content."""
        its = self.attachment("", content)[""]
        return {"document": {**its, "file_name": name}} if name else {"photo": [{**its, "width": 9, "height": 9}]}

    def attachment(self, kind: str, content: bytes | BaseException, preview: bytes = b"", **about: Any) -> Json:
        """The part of a message with something of this kind, as Telegram calls it, and with its preview."""

        def numbers(content: bytes | BaseException) -> Json:
            number = f"file-{len(self.telegram.files) + 1}"
            self.telegram.files[number] = content
            return {"file_id": number, "file_unique_id": f"same-{number}"}

        its = {**numbers(content), **({"thumbnail": numbers(preview)} if preview else {}), **about}
        return {kind: its, **({"document": its} if kind == "animation" else {})}

    def sends(self, person: int, **content: Any) -> Json:
        """A person sends something else than words. See `attachment`."""
        body = self.message(person, person, **content)
        self.push("business_message", body)
        return body

    def gives_file(self, content: bytes | BaseException, name: str = "", caption: str = "", **extra: Any) -> int:
        """The owner sends a photo or a file to the bot. Returns the number of their message."""
        self.push_to_bot(caption=caption, **self.file(content, name), **extra)
        number = self.telegram._id
        self.settle()
        return number

    def push_to_bot(self, **content: Any) -> None:
        who = {"id": OWNER, "type": "private", "first_name": "X"}
        self.push(
            "message",
            {"message_id": self.telegram.next_id(), "date": int(self.now), "chat": who, "from": who, **content},
        )

    def edits(self, body: Json, text: str) -> None:
        self.push("edited_business_message", {**body, "text": text})

    def deletes(self, *bodies: Json) -> None:
        self.push(
            "deleted_business_messages",
            {
                "business_connection_id": bodies[0]["business_connection_id"],
                "chat": bodies[0]["chat"],
                "message_ids": [body["message_id"] for body in bodies],
            },
        )

    def tell_bot(self, text: str, sender: int = OWNER, reply_to: int | None = None, **extra: Any) -> None:
        """Someone writes in their own chat with the bot."""
        message_id = self.telegram.next_id()
        if sender == OWNER:
            self.telegram.typed[message_id] = text
            self.telegram.sent_at[message_id] = self.now
        self.push(
            "message",
            {
                "message_id": message_id,
                "date": int(self.now),
                "text": text,
                **({"reply_to_message": self._replied_to(reply_to)} if reply_to else {}),
                **extra,
                "chat": {"id": sender, "type": "private"},
                "from": {"id": sender, "first_name": "X"},
            },
        )

    def _replied_to(self, message: int) -> Json:
        """Telegram gives the whole message that somebody replies to."""
        its = self.telegram.bot_chat.get(message, {})
        if "sticker" in its:
            return {"message_id": message, "sticker": its["sticker"], "from": {"id": 1, "is_bot": True}}
        text = self.telegram.typed.get(message) or self.telegram.bot_chat.get(message, {}).get("text")
        return {"message_id": message, **({"text": text} if text else {})}

    def press(self, message_id: int, data: str, sender: int = OWNER) -> None:
        if sender == OWNER and data.startswith("send:") and message_id in self.telegram.bot_chat:
            self._tapped.update((int(data.split(":")[1]), *part) for part in self.shown(message_id))
        self.push(
            "callback_query",
            {
                "id": f"q{self._update_id}",
                "from": {"id": sender, "first_name": "X"},
                "message": {"message_id": message_id},
                "data": data,
            },
        )

    # --- what the owner does ---

    def stops_the_answer(self) -> None:
        """They tap the stop button of the preview, and the answer ends."""
        before = len(self.events("agent_answered"))
        self.push("stopped_message_generation", self.telegram.owner_stops())

        def has_ended() -> bool:
            self.settle()
            return len(self.events("agent_answered")) > before

        until(has_ended)

    def button(self, label: str) -> tuple[int, str]:
        """The newest button whose label starts like this: its message and its data."""
        for message_id, message in reversed(self.telegram.bot_chat.items()):
            for row in message["markup"].get("inline_keyboard", []):
                for button in row:
                    if button["text"].startswith(label):
                        return message_id, button.get("callback_data") or button.get("url") or button["copy_text"][
                            "text"
                        ]
        raise AssertionError(f"no button {label!r} in {self.told}")

    def tap(self, label: str) -> None:
        self.press(*self.button(label))
        self.settle()

    def replies(self, text: str, to: int | None = None) -> None:
        """The owner replies to a message in their bot chat, the newest one if the test names none."""
        self.tell_bot(text, reply_to=to or max(self.telegram.bot_chat))
        self.settle()

    def types(self, text: str) -> int:
        """The owner types to the bot, without a reply to anything. Returns the number of their message."""
        self.tell_bot(text)
        number = max(self.telegram.typed)
        self.settle()
        return number

    def pair(self) -> None:
        self.tell_bot(f"/start {self.printed[-1].split()[-1]}")
        self.settle()

    def ready(self) -> Harness:
        """An owner who has been set up for long, so the welcome is over."""
        self.pair()
        self.bot.parts.app.change(welcome=None)
        self.connect(can_reply=True, can_read_messages=True)
        self.settle()
        return self

    def draft(self, *bubbles: str, person: int = MIRA, text: str = "how was ur day") -> None:
        """A person writes and is quiet, and a card with a draft appears."""
        self.claude.will(*(bubbles or ("pretty good haha",)))
        self.writes(person, text)
        self.settle()
        self.wait(5)

    # --- observations ---

    @property
    def told(self) -> list[str]:
        """What the owner sees of the bot now, the oldest first."""
        return [message["text"] for message in self.telegram.bot_chat.values()]

    def looks(self, message: int | None = None) -> list[tuple[str, str]]:
        """The parts of a message of the bot that look different, such as ("bold", "Details"). Without a number, those of
        the newest one."""
        its = self.telegram.bot_chat[message or max(self.telegram.bot_chat)]
        text = its["text"].encode("utf-16-le")
        return [
            (each["type"], text[each["offset"] * 2 : (each["offset"] + each["length"]) * 2].decode("utf-16-le"))
            for each in its["entities"]
        ]

    def cards(self, name: str = "Mira") -> list[str]:
        """The cards of a chat, from their own title on. See `own_part`."""
        about = {
            f"{what} {name}{more}"
            for what, more in (
                ("Draft for", ""),
                ("Question about", ""),
                ("No draft for", ""),
                ("Reaction for", ""),
                ("Look at", "'s chat before you write"),
            )
        }
        return [text for each in self.telegram.bot_chat if (text := self.own_part(each)).split("\n")[0] in about]

    def own_part(self, message: int | None = None) -> str:
        """A message of the bot, the newest one if the test names none. Of a card, it is what comes after the new messages
        of the person, which are the same on each kind of card. `test_new_messages.py` looks at those."""
        text = self.telegram.bot_chat[message or max(self.telegram.bot_chat)]["text"]
        return str(text).removeprefix(self._new_messages(message)).lstrip("\n")

    def _new_messages(self, message: int | None = None) -> str:
        """The start of a card, up to the end of its first quote."""
        its = self.telegram.bot_chat[message or max(self.telegram.bot_chat)]
        if not its["text"].startswith("New from "):
            return ""
        first = next(each for each in its["entities"] if each["type"].endswith("blockquote"))
        end = first["offset"] + first["length"]
        return str(its["text"].encode("utf-16-le")[: end * 2].decode("utf-16-le"))

    def labels(self) -> list[str]:
        """All buttons that the owner sees now."""
        rows = [row for each in self.telegram.bot_chat.values() for row in each["markup"].get("inline_keyboard", [])]
        return [button["text"] for row in rows for button in row]

    def shown(self, card: int) -> list[tuple[str, str, bool]]:
        """The draft on a card as the owner sees it: each quoted part is a message, and the sticker is right above the
        card. Of each one, it also says if the line above it shows a message that it replies to."""
        message = self.telegram.bot_chat[card]
        raw = message["text"].encode("utf-16-le")

        def is_reply(place: int) -> bool:
            """If the line right above this place says so."""
            return str(raw[: place * 2].decode("utf-16-le")).split("\n")[-2:][0].startswith("↩ to ")

        quotes = [each for each in message["entities"] if each["type"].endswith("blockquote")]
        parts = []
        for each in quotes[1 if self._new_messages(card) else 0 :]:  # The first quote is what the person wrote.
            start, end = each["offset"], each["offset"] + each["length"]
            parts.append(("text", raw[start * 2 : end * 2].decode("utf-16-le"), is_reply(start)))
        above = [each["text"] for number, each in self.telegram.bot_chat.items() if number < card][-1:]
        if "sticker above" in message["text"] and above and above[0].startswith("STICKER "):
            place = len(message["text"].rpartition("sticker above")[0].encode("utf-16-le")) // 2
            parts.append(("sticker", above[0].removeprefix("STICKER "), is_reply(place)))
        return parts

    def got(self, person: int = MIRA) -> list[str]:
        """What a person got in the owner's name."""
        return [each.get("text") or each["sticker"]["file_id"] for each in self.telegram.people.get(person, [])]

    def not_tapped(self) -> list[Part]:
        """The calls that no tap on Send explains. Each part of a card may go out once for a tap."""
        calls: Counter[Part] = Counter()
        for method, params in self.telegram.to_people:
            if method == "readBusinessMessage":
                assert self.telegram.people.get(params["chat_id"]), "read without a send"
                continue
            kind = {"sendMessage": "text", "sendSticker": "sticker"}.get(method, method)
            calls[params["chat_id"], kind, params.get(kind, ""), "reply_parameters" in params] += 1
        return list((calls - self._tapped).elements())

    def asked(self, index: int = -1) -> list[tuple[str, str]]:
        """The messages that Claude has with a request."""
        return [(message["by"], message["text"]) for message in self.claude.requests[index].data["messages"]]

    def stored(self) -> str:
        """Every byte on disk, to prove that something was not stored."""
        files = [path for path in sorted(self.data.rglob("*")) if path.is_file()]
        return "\n".join(f"{path}\n{path.read_bytes().decode('utf-8', 'ignore')}" for path in files)

    def events(self, *names: str) -> list[str]:
        """The lines of the log, or only the ones of these events."""
        return [line for line in self.log if not names or line.split()[4] in names]


def until(is_so: Callable[[], bool]) -> None:
    """For what happens in another thread. It takes no time of the made-up clock."""
    ends = monotonic() + SECONDS
    while not is_so():
        assert monotonic() < ends, "it never happened"
        sleep(0.001)
