"""What comes in from the owner's chats: new, edited and deleted messages, and which ones are never stored.

Everything here can happen twice for the same update, and then the second time changes nothing.
"""

from collections.abc import Set as AbstractSet
from typing import Any

from raven.agent.traces.deletion import Deletion
from raven.cards.replies import Replies
from raven.chats.attachments import file_in, in_words
from raven.chats.state import File, Message, label
from raven.chats.store import ChatStore
from raven.core import events as E
from raven.core.app_state import AppState
from raven.core.events import By, Skipped
from raven.core.log import Log
from raven.memory.corrections import Corrections
from raven.stickers.stickers import Stickers

Json = dict[str, Any]

TELEGRAM_SERVICE = 777000  # Telegram's own account. It sends login codes.
MEDIA = {
    "photo": "photo",
    "voice": "voice message",
    "video_note": "video message",
    "video": "video",
    "animation": "GIF",
    "audio": "audio",
    "document": "file",
    "location": "location",
    "contact": "contact",
    "poll": "poll",
    "story": "story",
}
UNREADABLE = "[a message that I can't read]"
BY_THE_APP = "sender_business_bot"  # In a message that this app sent for the owner.
NOT_THEIRS = {"forward_origin", "via_bot", BY_THE_APP}


def _is_other(before: File, now: File) -> bool:
    """If an edit put another attachment in the place of this one. One from the import has no name at Telegram, but the
    same content has the same size."""
    return before.same != now.same if before.same else before.size != now.size


class MessageHandler:
    def __init__(
        self,
        chats: ChatStore,
        stickers: Stickers,
        corrections: Corrections,
        replies: Replies,
        forgotten: Deletion,
        app: AppState,
        log: Log,
    ) -> None:
        self._chats = chats
        self._stickers = stickers
        self._corrections = corrections
        self._replies = replies
        self._forgotten = forgotten
        self._app = app
        self._log = log

    def on_message(self, message: Json) -> None:
        chat = int(message["chat"]["id"])
        if why := self._never_stored(message):
            self._log.event(E.MESSAGE_SKIPPED, why=why)
            if why is Skipped.BOT and self._chats.exists(chat):
                self._forget(chat)  # The owner wrote first, and only now it shows that the other side is a bot.
            return
        self._learn_names(message)
        if message["message_id"] in {each.id for each in self._chats.messages(chat)}:
            self._log.event(E.MESSAGE_REPEATED, chat=chat)
            return
        new = self._read(message)
        if BY_THE_APP in message:
            self._replies.app_wrote(chat, new.text)
        elif new.by is By.OWNER:
            self._replies.owner_wrote(chat, new.text)
            if "sticker" in message and not new.not_their_words:
                self._stickers.owner_used(chat, message["sticker"])
        else:
            self._replies.person_wrote(chat, new.at)
        self._chats.put(chat, new)
        self._log.event(E.MESSAGE_STORED, chat=chat, by=new.by, length=len(new.text))

    def on_edited(self, message: Json) -> None:
        """Telegram also reports an edit when no text changed."""
        chat = int(message["chat"]["id"])
        before = next((each for each in self._chats.messages(chat) if each.id == message["message_id"]), None)
        if before is None:  # It was never stored, or it is older than the latest ones. Then a trace can still have it.
            self._not_here(chat, {message["message_id"]}, are_deleted=False)
            return
        self._learn_names(message)
        now = self._read(message)
        has_other_file = before.file and now.file and _is_other(before.file, now.file)
        if now.text == before.text and not has_other_file:
            return
        self._changed(chat, {before.id})
        self._chats.put(chat, before.with_new(text=now.text, file=now.file))
        self._log.event(E.MESSAGE_EDITED, chat=chat, by=before.by)

    def on_deleted(self, deleted: Json) -> None:
        chat, numbers = int(deleted["chat"]["id"]), set(deleted["message_ids"])
        there = {each.id for each in self._chats.messages(chat)}
        if not there & numbers:
            self._not_here(chat, numbers, are_deleted=True)
            return
        if there <= numbers:
            self._forget(chat, numbers)
            return
        self._changed(chat, numbers, are_deleted=True)
        self._chats.remove(chat, numbers)
        self._log.event(E.MESSAGES_DELETED, chat=chat, count=len(there & numbers))

    def on_unreadable(self, what: Json) -> None:
        """A bug stopped one of the others. If it was about a known chat, Claude looks at it again."""
        chat = (what.get("chat") or {}).get("id")
        if isinstance(chat, int) and self._chats.exists(chat):
            self._changed(chat)

    def _changed(self, chat: int, numbers: AbstractSet[int] = frozenset(), are_deleted: bool = False) -> None:
        """Call it before the messages change on the disk, so that a stop in between loses nothing."""
        self._forgotten.chat(chat)
        self._corrections.changed(chat, numbers, are_deleted)
        self._replies.changed(chat)

    def _not_here(self, chat: int, numbers: AbstractSet[int], are_deleted: bool) -> None:
        """Nobody knows if a trace has the message that changed. The memory can name one that is older than the latest."""
        if self._chats.exists(chat):
            self._forgotten.chat(chat)
            self._corrections.changed(chat, numbers, are_deleted)

    def _forget(self, chat: int, numbers: AbstractSet[int] = frozenset()) -> None:
        """`numbers`: other messages of the chat that were deleted, and aren't stored any more."""
        self._corrections.chat_gone(chat, {*numbers, *(each.id for each in self._chats.messages(chat))})
        self._forgotten.chat(chat, with_conversation=True)
        self._replies.gone(chat)
        self._chats.delete(chat)

    def _never_stored(self, message: Json) -> Skipped | None:
        chat, sender = message["chat"], message["from"]
        if chat["type"] != "private":
            return Skipped.GROUP
        if chat["id"] == TELEGRAM_SERVICE:
            return Skipped.SERVICE
        if chat["id"] == self._app.now.owner:
            return Skipped.SAVED_MESSAGES
        # Telegram gives such usernames to bots only.
        is_bot = sender.get("is_bot") or (chat.get("username") or "").lower().endswith("bot")
        return Skipped.BOT if is_bot else None

    def _learn_names(self, message: Json) -> None:
        chat, sender = message["chat"], message["from"]
        self._chats.know(chat["id"], chat.get("first_name") or "", chat.get("last_name") or "", chat.get("username"))
        if sender["id"] == self._app.now.owner:
            self._app.know_owner(sender)

    def _read(self, message: Json) -> Message:
        by = By.OWNER if message["from"]["id"] == self._app.now.owner else By.PERSON

        def redact(text: str) -> str:
            return self._chats.redact(message["chat"]["id"], text)

        text = redact(message.get("text") or message.get("caption") or in_words(message))
        if sticker := message.get("sticker"):
            name = label(sticker.get("emoji") or "")
        else:
            name = next((f"[{name}]" for key, name in MEDIA.items() if key in message), "")
        return Message(
            id=message["message_id"],
            at=message["date"],
            by=by,
            text=f"{name} {text}".strip() or UNREADABLE,
            not_their_words=by is By.OWNER and not NOT_THEIRS.isdisjoint(message),
            file=file_in(message, redact),
        )
