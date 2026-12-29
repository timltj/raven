"""The owner's own chat with the bot: what they see there, and who answers what they tap and type.

A message that must go is first on a list on disk, so a stop never leaves it there for good. A place, such as the menu,
has one message at most: the new one comes first, and then the old one goes.

Any message can be gone at any time, because Telegram's auto-delete takes it or the owner does, and nobody tells the app.
So what still counts is on the disk and never only in a message, `edit` says if its message was there, and `discard`
takes one that is gone too. `tests/raven/test_gone.py` tries it with each kind of message.
"""

import re
from collections.abc import Callable, Sequence
from functools import partial
from typing import Any

from raven.core import events as E
from raven.core.app_state import AppState
from raven.core.events import Button
from raven.core.log import Log
from raven.telegram.api import Refusal, Telegram, TelegramError, TelegramRejectedError
from raven.telegram.rich_text import RichText, lines, title

Json = dict[str, Any]
COPY = "copy_text "  # The data of a button that copies the text after it.
PACK_LINK = "https://t.me/addstickers/"  # Before the name of a pack. The only web address that a button can open.
IS_PACK_LINK = re.compile(re.escape(PACK_LINK) + "[A-Za-z0-9_]+")
# Rows of buttons. Each one has a label and "action:value:value", a tg:// link, the link of a pack, or `COPY` with a
# text.
Buttons = Sequence[Sequence[tuple[str, str]]]
OnButton = Callable[[list[str], int], str]  # Gets the values and the tapped message, and returns a short answer.
# Gets a reply of the owner: the message that they replied to, the id of their own one and their words. It stores the
# words, so that a stop can't lose them.
OnReply = Callable[[Json, int, str], object]
# Gets what they type without a reply: the id of their message and their words. It stores them too.
OnText = Callable[[int, str], object]
OnStop = Callable[[int], object]  # Gets the number of the preview that they stopped.
Do = Callable[[], object]
OnSticker = Callable[[int, Json], object]  # The id of their message, and the sticker in it.
# Gets their whole message with something else than words, and returns what they must hear if it isn't taken.
OnFile = Callable[[Json], str]
CONTENT = {"photo", "document", "voice", "video", "video_note", "audio", "animation"}

REFUSED = 0  # In place of the number of a message: Telegram will never take it.
MAX_LINK = 8000  # Telegram took 8032 characters in a test on 26 Dec 2026. The documents give no limit.
RED = Button.REMOVE_YES.value
# Places.
MENU, CONNECTION, PACKS = "menu", "connection", "packs"
TROUBLE, DIGEST, AWAY = "trouble", "digest", "away"
FORWARDED = lines(title("I don't use forwarded messages"), "I only use what you type yourself.")
NOT_TAKEN = title("I can't use this")
OLD_BUTTON = "This button no longer works."
AT_ONCE = 100  # Messages in one call of `deleteMessages`. Telegram takes no more.
OLD = lines(title("This is old"), "Telegram doesn't let me delete it any more.")  # It does so for 48 hours.
NO_PREVIEW = {"is_disabled": True}  # Telegram opens a link by itself to make a preview.


class BotChat:
    def __init__(self, telegram: Telegram, app: AppState, log: Log) -> None:
        self._telegram = telegram
        self._app = app
        self._log = log
        self.sent = 0  # How many messages since the start. Each one takes the preview of an answer away.
        self._buttons: dict[Button, OnButton] = {}
        self._commands: dict[str, Do] = {}
        self._on_reply: OnReply = lambda replied, own, text: None
        self._on_text: OnText = lambda own, text: None
        self._on_sticker: OnSticker = lambda own, sticker: None
        self._on_file: OnFile = lambda message: ""
        self._stored: dict[str, OnText] = {}
        self.on_stop: OnStop = lambda number: None

    def connect(
        self,
        buttons: dict[Button, OnButton],
        commands: dict[str, Do],
        on_reply: OnReply,
        on_text: OnText,
        on_sticker: OnSticker,
        on_file: OnFile,
        stored: dict[str, OnText],
        on_stop: OnStop,
    ) -> None:
        """Say who answers what. Only `app.py` calls this. `stored` are the commands that count like their words: they are
        on the disk before Telegram forgets them, and stay in the chat."""
        self._buttons, self._commands, self._on_reply = buttons, commands, on_reply
        self._on_text, self._on_sticker, self._on_file = on_text, on_sticker, on_file
        self._stored = stored
        self.on_stop = on_stop

    # --- from the owner ---

    def take(self, message: Json) -> Do | None:
        """Store what the owner typed. What is left to do can only answer them, so a stop may lose it."""
        text, own = message.get("text", "").strip(), message["message_id"]
        if sticker := message.get("sticker"):
            return lambda: self._on_sticker(own, sticker)
        if "forward_origin" in message and not CONTENT & message.keys():
            return lambda: self.tell(FORWARDED)
        if CONTENT & message.keys():
            return self._take_file(message)
        if text.startswith("/") or not text:
            name = text.removeprefix("/")
            if name in self._stored:
                self._stored[name](own, text)
                return _nothing
            command = self._commands.get(name)
            # An unknown one stays, so that they see their mistake.
            return partial(self._open, command, own) if command else self._commands["help"]
        if replied := message.get("reply_to_message"):
            if "sticker" in replied and (replied.get("from") or {}).get("id") == message["from"]["id"]:
                # A sticker has no words of its own, so this is how they ask about one that they sent.
                return self._take_file({**_without_reply(message), "sticker": replied["sticker"], "caption": text})
            self._on_reply(replied, own, text)
        else:
            self._on_text(own, text)
        return _nothing

    def _take_file(self, message: Json) -> Do:
        problem = self._on_file(message)
        return (lambda: self.tell(lines(NOT_TAKEN, problem))) if problem else _nothing

    def _open(self, command: Do, message: int) -> None:
        """What they typed goes, so that the page alone stays."""
        command()
        self.discard([message])

    def on_tap(self, query: Json) -> None:
        action, *values = query.get("data", "").split(":")
        toast = OLD_BUTTON
        if action in self._buttons:
            button = Button(action)
            self._log.event(E.BUTTON_TAPPED, button=button)
            toast = self._buttons[button](values, query["message"]["message_id"])
        try:
            self._telegram.call("answerCallbackQuery", callback_query_id=query["id"], text=toast)
        except TelegramRejectedError:
            pass  # Telegram refuses an answer to an old tap. The tap itself still counts.

    # --- to the owner ---

    def tell(
        self,
        text: RichText,
        buttons: Buttons = (),
        sound: bool = True,
        wants_reply: bool = False,
        reply_to: int | None = None,
    ) -> int:
        """Write to the owner, and return the number of the message, or `REFUSED`. It hangs on the message `reply_to`, or
        on nothing if that one is gone."""
        markup: Json = _keyboard(buttons) if buttons else {}
        if wants_reply:
            markup["force_reply"] = True
        extra: Json = {"link_preview_options": NO_PREVIEW, **_as_reply(reply_to)}
        if markup:
            extra["reply_markup"] = markup
        if not sound:
            extra["disable_notification"] = True
        return self._send("sendMessage", text=text.text, entities=text.entities, **extra)

    def show_typing(self) -> None:
        """Telegram shows it for 5 seconds. It is only a sign of life, so nothing waits for it."""
        try:
            self._telegram.call("sendChatAction", chat_id=self._app.now.owner, action="typing")
        except TelegramError:
            pass

    def show_live(self, number: int, text: RichText, can_stop: bool, keep_on_stop: bool) -> None:
        """Show an answer that is being written, or what Claude thinks: a preview that is no message, and that goes by itself. A
        new text with the same number takes the place of the one before. Without a text, Telegram says "Thinking…". With
        `can_stop`, it has a button, and `on_stop` gets the number."""
        its: Json = {"draft_id": number, "text": text.text, "entities": text.entities}
        if can_stop:
            its |= {"can_stop": True, "keep_on_stop": keep_on_stop}
        self._telegram.call("sendMessageDraft", chat_id=self._app.now.owner, **its)

    def edit(self, message: int, text: RichText, buttons: Buttons) -> bool:
        """Show something else in a message. It makes no sound. True also if the message shows exactly that already,
        such as after a double tap. False if Telegram refuses, such as if it is gone."""
        try:
            self._telegram.call(
                "editMessageText",
                chat_id=self._app.now.owner,
                message_id=message,
                text=text.text,
                entities=text.entities,
                reply_markup=_keyboard(buttons),
                link_preview_options=NO_PREVIEW,
            )
        except TelegramRejectedError as error:
            if error.code != 400:
                raise
            return error.about is Refusal.NOT_MODIFIED
        return True

    def show_sticker(self, sticker: str) -> int:
        """Without a sound, because its card comes right after it. Return the number of the message, or `REFUSED`."""
        return self._send("sendSticker", sticker=sticker, disable_notification=True)

    def _send(self, method: str, **content: Any) -> int:
        """With 400, Telegram refuses what is in a new message, so it will never take it. Any other error is raised, and
        the message can come again."""
        try:
            message = int(self._telegram.call(method, chat_id=self._app.now.owner, **content)["message_id"])
        except TelegramRejectedError as error:
            if error.code != 400:
                raise
            return REFUSED
        self.sent += 1
        return message

    def put(
        self,
        place: str,
        text: RichText,
        buttons: Buttons = (),
        sound: bool = True,
        message: int | None = None,
        wants_reply: bool = False,
    ) -> bool:
        """Show a message in a place. The one that was there goes, also if Telegram will never take the new one: it is
        old, and its buttons could act on what the owner can't see. False then. With `message`, which the owner tapped,
        that one changes and is in the place from now on."""
        before = self._app.now.places.get(place)
        if message is None or not self._turn(message, text, buttons):
            message = self.tell(text, buttons, sound, wants_reply)
        if message == REFUSED:
            self.empty(place)
            self._log.event(E.MESSAGE_REFUSED)
            return False
        self._app.change(places={**self._app.now.places, place: message})
        self.discard([before] if before and before != message else [])
        return True

    def _turn(self, message: int, text: RichText, buttons: Buttons) -> bool:
        """Show another page in this message. If that can't be, it goes."""
        if self.edit(message, text, buttons):
            return True
        self.discard([message])
        return False

    def put_again(self, place: str, text: RichText) -> None:
        """Change the message that is in a place. If none is there, or it is gone, a new one comes."""
        self.put(place, text, message=self._app.now.places.get(place))

    def correct(self, place: str, text: RichText) -> None:
        """Change the message that is in a place, if it is still there. Nothing comes in place of one that is gone."""
        if message := self._app.now.places.get(place):
            try:
                self.edit(message, text, ())
            except TelegramError:
                pass

    def place(self, place: str) -> int | None:
        """The message that is in this place."""
        return self._app.now.places.get(place)

    def is_in(self, place: str, message: int) -> bool:
        return self.place(place) == message

    def empty(self, place: str) -> None:
        """Nothing is in this place any more."""
        if message := self._app.now.places.get(place):
            self.discard([message])
            self._app.change(places={name: each for name, each in self._app.now.places.items() if name != place})

    def discard(self, messages: Sequence[int]) -> None:
        """These messages must go, also ones that the owner typed. `tidy` deletes them."""
        if messages:
            self._app.change(to_delete=[*dict.fromkeys([*self._app.now.to_delete, *messages])])

    def clear(self, last: int) -> None:
        """All messages up to this one must go, whoever wrote them. Telegram numbers the messages of this chat in their order, so
        nobody has to keep a list of them. What they showed is on the disk: a card comes back from `/inbox`."""
        now = self._app.now
        first = now.clearing[0] if now.clearing else now.cleared + 1
        self._app.change(
            places={name: each for name, each in now.places.items() if each > last},
            to_delete=[each for each in now.to_delete if each > last],
            clearing=(first, last) if first <= last else now.clearing,
            cleared=max(last, now.cleared),
        )

    def _clear(self) -> None:
        """The newest ones first. Telegram refuses a call with one that is older than 48 hours, so then a smaller call finds
        the last one that can still go. All before it are older, and stay."""
        size = AT_ONCE
        while waiting := self._app.now.clearing:
            low, high = waiting
            first = max(low, high - size + 1)
            these = [*range(first, high + 1)]
            try:
                self._telegram.call("deleteMessages", chat_id=self._app.now.owner, message_ids=these)
            except TelegramRejectedError as error:
                if error.code != 400:  # Such as too many calls. It goes on in a later step.
                    raise
                if len(these) > 1:
                    size = len(these) // 2
                    continue
                first = low
            self._app.change(clearing=(low, first - 1) if first > low else None)

    def tidy(self) -> None:
        self._clear()
        while waiting := self._app.now.to_delete:
            self._delete(waiting[0])
            self._app.change(to_delete=waiting[1:])

    def _delete(self, message: int) -> None:
        its: Json = {"chat_id": self._app.now.owner, "message_id": message}
        old: Json = {"text": OLD.text, "entities": OLD.entities}
        for method, extra in (("deleteMessage", {}), ("editMessageText", old)):
            try:
                self._telegram.call(method, **its, **extra)
                return
            except TelegramRejectedError as error:
                if error.code != 400:  # Such as too many calls. It comes again.
                    raise
        # The owner deleted it themselves, or they typed it and it is too old.


def _nothing() -> None:
    """What the owner sent is stored, and a run answers it."""


def _without_reply(message: Json) -> Json:
    return {name: value for name, value in message.items() if name != "reply_to_message"}


def _as_reply(message: int | None) -> Json:
    """The owner or Telegram's auto-delete can have deleted that message. Without the second field, Telegram then refuses
    the new one."""
    return {"reply_parameters": {"message_id": message, "allow_sending_without_reply": True}} if message else {}


def _keyboard(buttons: Buttons) -> Json:
    return {
        "inline_keyboard": [
            [{"text": label, **_action(data), **_color(data)} for label, data in row] for row in buttons
        ]
    }


def _color(data: str) -> Json:
    return {"style": "danger"} if data.split(":")[0] == RED else {}


def _action(data: str) -> Json:
    if data.startswith(COPY):
        return {"copy_text": {"text": data.removeprefix(COPY)}}
    is_link = data.startswith("tg://") or IS_PACK_LINK.fullmatch(data)
    return {"url" if is_link else "callback_data": data}
