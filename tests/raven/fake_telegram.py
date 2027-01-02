"""A made-up Telegram: it keeps what the owner sees in their bot chat, and refuses what the real one refuses."""

from collections.abc import Callable
from dataclasses import dataclass
from time import monotonic, sleep
from typing import Any

from raven.telegram.api import FileTooLargeError, Refusal, TelegramRejectedError

Json = dict[str, Any]
OWNER = 1001
DAY = 24 * 3600
LIVE = 30  # Seconds that Telegram shows the preview of `sendMessageDraft`.
SECONDS = 10  # In real time, for a call that is held. A test that needs more has gone wrong.


@dataclass(frozen=True)
class Goes:
    """What happens to one message for a person. If `arrives` is false, the person never gets it. If `reports` is true,
    Telegram also gives it to the app as an update, before the answer to the call."""

    arrives: bool = True
    error: BaseException | None = None
    reports: bool = False
    as_reply: bool = True  # False: the answered message is gone, and Telegram sends it without the reply.


class FakeTelegram:
    def __init__(self) -> None:
        self.queue: list[Json] = []
        self.calls: list[tuple[str, Json]] = []
        self.waits: list[int] = []  # How long the app was ready to wait for updates, each time.
        self.holds = False  # Then a call for updates ends only when one comes.
        self._asked_from = -1  # The number in the last one.
        self.bot_chat: dict[int, Json] = {}  # What the owner sees now of the bot.
        self.typed: dict[int, str] = {}  # What the owner typed to the bot and still sees.
        self.sounds: list[str] = []  # The messages to the owner that made a sound. An edit never makes one.
        self.toasts: list[str] = []  # The short answers to taps.
        self.connections: dict[str, Json] = {}
        self.fail: dict[str, BaseException] = {}  # The methods that don't work now, and their errors.
        self.description = ""  # What Telegram shows in an empty chat with the bot.
        self.never_takes = ""  # It refuses each new message to the owner that has this in its text.
        self.deleted: set[int] = set()
        self.sent_at: dict[int, float] = {}
        self.now: Callable[[], float] = lambda: 0.0
        self._id = 5000
        self._live: tuple[float, Json] | None = None
        self.people: dict[int, list[Json]] = {}  # What each person got.
        self.read: list[tuple[int, int]] = []  # Up to which message a chat was marked as read.
        self.chats: dict[int, Json] = {}  # Each private chat, as Telegram describes it.
        self.newest: dict[int, int] = {}  # The last message of each person.
        self.wrote_at: dict[int, float] = {}  # When each person last wrote.
        self.goes: list[Goes] = []  # What happens to the next messages for people. Without one, they arrive.
        self.report: Callable[[Json], None] = lambda message: None  # Gives the app an update about a sent message.
        self.packs: dict[str, Json] = {}
        self.files: dict[str, bytes | BaseException] = {}  # The content by its number, or what a download raises.
        self.downloads: list[str] = []
        self.answers_nonsense = False  # To the calls that write to a person.

    def next_id(self) -> int:
        self._id += 1
        return self._id

    @property
    def live(self) -> str:
        """The live thinking that the owner sees now. It goes by itself, or when the bot sends a message."""
        return self._live[1]["text"] if self._live and self.now() - self._live[0] < LIVE else ""

    @property
    def previews(self) -> list[str]:
        """All live thinking until now, also what took the place of a thought."""
        return [params["text"] for method, params in self.calls if method == "sendMessageDraft"]

    @property
    def to_people(self) -> list[tuple[str, Json]]:
        """The calls that could write to someone else than the owner, or act in one of their chats."""
        return [
            (method, params)
            for method, params in self.calls
            if "business_connection_id" in params
            and method != "getBusinessConnection"
            or params.get("chat_id", OWNER) != OWNER
        ]

    def call(self, method: str, **params: Any) -> Any:
        if method in self.fail:
            raise self.fail[method]
        if method == "getUpdates":
            return self._updates(params["offset"], params["timeout"])
        self.calls.append((method, params))
        handler = getattr(self, f"_{method}", None)
        return handler(params) if handler else True

    def _updates(self, number: int, seconds: int) -> list[Json]:
        """Telegram waits longer than it was asked to, if that is less than 3 seconds and the number is the one of the call
        before."""
        self.waits.append(seconds)
        is_held, self._asked_from = self.holds and (seconds >= 3 or number == self._asked_from), number
        ends = monotonic() + SECONDS
        while True:
            while self.queue and self.queue[0]["update_id"] < number:  # Only at the front: a test adds at the end.
                self.queue.pop(0)
            if self.queue or not is_held or not self.holds:
                return self.queue[:100]
            assert monotonic() < ends, "the app waits for Telegram, and does nothing else"
            sleep(0.001)

    def download(self, file: str, most: int, seconds: float) -> bytes:
        self.downloads.append(file)
        content = self.files.get(file, TelegramRejectedError(400))
        if isinstance(content, BaseException):
            raise content
        if len(content) > most:
            raise FileTooLargeError("made up")
        return content

    def _getBusinessConnection(self, params: Json) -> Json:
        if params["business_connection_id"] not in self.connections:
            raise TelegramRejectedError(400)
        return self.connections[params["business_connection_id"]]

    def _getMe(self, params: Json) -> Json:
        return {"id": 12, "is_bot": True, "first_name": "Raven", "username": "made_up_raven_bot"}

    def _getMyDescription(self, params: Json) -> Json:
        return {"description": self.description}

    def _setMyDescription(self, params: Json) -> bool:
        if len(params["description"]) > 512:
            raise TelegramRejectedError(400)
        self.description = params["description"]
        return True

    def _answerCallbackQuery(self, params: Json) -> bool:
        self.toasts.append(params["text"])
        return True

    def _to_person(self, params: Json, content: Json) -> Json:
        """Send in the owner's name."""
        person, connection = params["chat_id"], self.connections[params["business_connection_id"]]
        goes = self.goes.pop(0) if self.goes else Goes()
        if not (connection["is_enabled"] and connection["rights"].get("can_reply")):
            raise TelegramRejectedError(403)
        if self.now() - self.wrote_at.get(person, 0) >= DAY:
            raise TelegramRejectedError(400)
        message = {
            "message_id": self.next_id(),
            "date": int(self.now()),
            "business_connection_id": params["business_connection_id"],
            "chat": self.chats[person],
            "from": {"id": OWNER, "is_bot": False, "first_name": "Theo"},
            "sender_business_bot": {"id": 1, "is_bot": True, "first_name": "Bot"},
            **(
                {"reply_to_message": params["reply_parameters"]}
                if "reply_parameters" in params and goes.as_reply
                else {}
            ),
            **content,
        }
        if goes.arrives:
            self.people.setdefault(person, []).append(message)
        if goes.reports:
            self.report(message)
        if goes.error:
            raise goes.error
        return {} if self.answers_nonsense else message

    def _sendMessageDraft(self, params: Json) -> bool:
        if params["text"]:  # Without a text, Telegram itself writes "Thinking…".
            self._check(params)
        known = {"chat_id", "draft_id", "text", "entities", "can_stop", "keep_on_stop"}
        if not params["draft_id"] or params.keys() - known:
            raise TelegramRejectedError(400)
        self._live = (self.now(), {**params, "text": params["text"] or "Thinking…"})
        return True

    def owner_stops(self) -> Json:
        """The owner taps the stop button of the preview that they see. Returns what the app hears of it."""
        assert self.live and self._live and self._live[1].get("can_stop"), "there is no stop button"
        shown = self._live[1]
        if not shown.get("keep_on_stop"):
            self._live = None
        return {"chat": {"id": OWNER, "type": "private"}, "draft_id": shown["draft_id"]}

    def _readBusinessMessage(self, params: Json) -> bool:
        if not self.connections[params["business_connection_id"]]["rights"].get("can_read_messages"):
            raise TelegramRejectedError(403)
        self.read.append((params["chat_id"], params["message_id"]))
        return True

    def _getStickerSet(self, params: Json) -> Json:
        if params["name"] not in self.packs:
            raise TelegramRejectedError(400)
        return self.packs[params["name"]]

    def _sendSticker(self, params: Json) -> Json:
        if "business_connection_id" in params:
            return self._to_person(params, {"sticker": {"file_id": params["sticker"]}})
        message_id = self.next_id()
        self.sent_at[message_id] = self.now()
        self._live = None
        packs = (each for pack in self.packs.values() for each in pack["stickers"])
        its: Json = next((each for each in packs if each["file_id"] == params["sticker"]), {})
        text = f"STICKER {params['sticker']}"
        self.bot_chat[message_id] = {"text": text, "markup": {}, "entities": [], "sticker": its}
        if not params.get("disable_notification"):
            self.sounds.append("STICKER")
        return {"message_id": message_id, "date": int(self.now())}

    def _sendMessage(self, params: Json) -> Json:
        self._check(params)
        if "business_connection_id" in params:
            return self._to_person(params, {"text": params["text"]})
        message_id = self.next_id()
        self.sent_at[message_id] = self.now()
        if params["chat_id"] == OWNER:
            if self.never_takes and self.never_takes in params["text"]:
                raise TelegramRejectedError(400)
            self._live = None
            self._show(message_id, params)
            if not params.get("disable_notification"):
                self.sounds.append(params["text"])
        return {"message_id": message_id, "date": int(self.now()), "text": params["text"]}

    def _editMessageText(self, params: Json) -> bool:
        self._check(params)
        if (before := self.bot_chat.get(params["message_id"])) is None:
            raise TelegramRejectedError(400, Refusal.GONE)
        self._show(params["message_id"], params)
        if self.bot_chat[params["message_id"]] == before:
            raise TelegramRejectedError(400, Refusal.NOT_MODIFIED)
        return True

    def _deleteMessage(self, params: Json) -> bool:
        message_id = params["message_id"]
        if message_id in self.deleted:
            raise TelegramRejectedError(400, Refusal.GONE)
        if self.now() - self.sent_at.get(message_id, self.now()) >= 48 * 3600:
            raise TelegramRejectedError(400)
        self.owner_deletes(message_id)
        return True

    def _deleteMessages(self, params: Json) -> bool:
        """It skips those that aren't there, and refuses all if one is too old."""
        numbers = params["message_ids"]
        there = [each for each in numbers if each in self.sent_at and each not in self.deleted]
        if not 0 < len(numbers) <= 100 or any(self.now() - self.sent_at[each] >= 48 * 3600 for each in there):
            raise TelegramRejectedError(400)
        for each in there:
            self.owner_deletes(each)
        return True

    def owner_deletes(self, message_id: int) -> None:
        self.deleted.add(message_id)
        self.bot_chat.pop(message_id, None)
        self.typed.pop(message_id, None)

    def _show(self, message_id: int, params: Json) -> None:
        markup = params.get("reply_markup") or {}
        self.bot_chat[message_id] = {
            "text": params["text"],
            "markup": {} if markup == {"inline_keyboard": []} else markup,  # No buttons are no keyboard.
            "entities": params.get("entities", []),
            "reply_to": self._replied(params),
        }

    def _replied(self, params: Json) -> int | None:
        """The message that this one hangs on. None if it hangs on nothing, also because that message is gone."""
        reply = params.get("reply_parameters", {"message_id": None})
        return None if reply["message_id"] in self.deleted else reply["message_id"]

    def _check(self, params: Json) -> None:
        """Refuse what Telegram refuses. The text counts in UTF-16 units, so an emoji is two."""
        assert "parse_mode" not in params, "a name or a message could change the look"
        length = len(params["text"].encode("utf-16-le")) // 2
        buttons = [button for row in (params.get("reply_markup") or {}).get("inline_keyboard", []) for button in row]
        if (
            not 0 < length <= 4096
            or "business_connection_id" not in params
            and (reply := params.get("reply_parameters"))
            and reply["message_id"] in self.deleted
            and not reply.get("allow_sending_without_reply")
            or any(not button["text"] or len(button.get("callback_data", "").encode()) > 64 for button in buttons)
            or any(len(button.get("copy_text", {"text": "x"})["text"]) not in range(1, 257) for button in buttons)
            or any(
                each["length"] <= 0 or each["offset"] + each["length"] > length for each in params.get("entities", [])
            )
        ):
            raise TelegramRejectedError(400)
