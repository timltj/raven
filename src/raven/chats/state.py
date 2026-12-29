"""The state of a chat: the small file `state.json` in its folder. All that a restart must know is here."""

from typing import Any

from pydantic import field_validator

from raven.core.events import By, FileKind, NoSend, Shows
from raven.core.storage import Record


class File(Record):
    """An attachment, as Telegram describes it. Its content is only at Telegram, or on the disk if the import brought it
    in. See `attachments.py` and `imported_attachments.py`."""

    id: str  # To download it. Only this bot can use it. Empty if the export didn't have it.
    same: str  # Telegram's name for the content. The same one can have several ids. Empty in one from the import.
    kind: FileKind
    name: str = ""  # Without private details. A photo has none.
    too_large: bool = False  # For Telegram, which gives it to no bot then.
    size: int = 0  # In bytes. This and all below is 0 or empty if Telegram doesn't say it.
    seconds: int = 0  # The length of a video, a voice message or a song.
    title: str = ""  # Of a song, without private details, as its artist.
    artist: str = ""
    preview: str = ""  # Telegram's number of a small picture of it.


class Message(Record):
    """One line of `history.jsonl`."""

    id: int  # Telegram's number. A later message has a higher one.
    at: int
    by: By
    text: str  # Without private details.
    not_their_words: bool = False  # From the owner, but it doesn't show how they write, such as a forwarded text.
    file: File | None = None


class Sticker(Record):
    id: str  # To send it. Only this bot can use it.
    file: str  # Telegram's name for the picture. The same one can have several ids.
    emoji: str
    kind: FileKind = FileKind.STICKER  # A still one, one with a video, or one in motion.
    preview: str = ""  # As in `File`.


def label(emoji: str) -> str:
    """What stands for a sticker in a text."""
    return f"[sticker {emoji}]"


class Card(Record):
    """The one card of this chat in the owner's bot chat."""

    shows: Shows
    version: str  # The messages that it is about. See `ChatStore.version`.
    run: str  # The id of the run that made it, for the log.
    bubbles: list[str] = []  # The draft: each one is a message.
    sticker: Sticker | None = None  # The last message of the draft.
    sticker_shown: bool = False  # It is in the bot chat, right above the card.
    # The message of the chat that each message of the draft replies to, or 0. The one of the sticker is the last.
    reply_to: list[int] = []
    reaction: str = ""  # An emoji that the owner could add themselves,
    react_to: int = 0  # and the message for it.
    for_owner: str = ""  # The question, or why there is no draft.
    note: str = ""  # What the app says beside the draft or the question.
    blocked: NoSend | None = None  # Why the card has no Send, as the owner sees it now.
    tried: int = 0  # So many messages of the draft are out, or may be. Written before each one goes. See `send.py`.
    explains: bool = False  # What its buttons do. Only the first draft of a new owner does it.
    sound: bool = True
    urgent: bool = False
    serious: bool = False  # It tells the owner to review the draft.
    message: int | None = None  # Its message in the bot chat. None until it is shown.
    beside: list[int] = []  # Messages of the bot chat that go with it, such as what the owner typed for it.
    replaces: list[int] = []  # Messages that go once this card is shown.
    as_of: int = (
        0  # The number of the run that made it, for the trace of one that gets it. See `agent/traces/deletion.py`.
    )
    since: int | None = None  # It shows the messages of the person after this one. None in a card of an older app.
    asks_change: list[int] = []  # The ones of `beside` that ask what to change in the draft.

    @field_validator("shows", mode="before")
    @classmethod
    def _key_points(cls, given: Any) -> Any:
        """Before version 9, a serious message got these. The owner answered them like a question."""
        return Shows.QUESTION if given == "key_points" else given

    @field_validator("reply_to", mode="before")
    @classmethod
    def _of_an_older_app(cls, given: Any) -> Any:
        """Before version 7, only the first message could be a reply."""
        return [given] if isinstance(given, int) else given

    @property
    def parts(self) -> list[tuple[str | Sticker, int]]:
        """The messages of the draft in their order, each with the message that it replies to, or 0."""
        parts: list[str | Sticker] = [*self.bubbles, *([self.sticker] if self.sticker else [])]
        return list(zip(parts, [*self.reply_to, *[0] * len(parts)], strict=False))

    @property
    def messages(self) -> list[int]:
        """All that goes with it."""
        return [each for each in (self.message, *self.beside, *self.replaces) if each]


class OldCard(Record):
    """What the conversation knows of a card to which the owner replied, for its trace."""

    chat: int
    run: str
    as_of: int  # As in `Card`: 0 if a conversation made it.


class Edited(Record):
    """A message that was edited or deleted, until the memory is right again."""

    id: int  # Telegram's number.
    at: int  # Now, so that a second edit is not taken for the first.
    is_deleted: bool = False


class ChatState(Record):
    name: str  # The first name, as Telegram has it.
    username: str | None = None
    surnames: list[str] = []  # As marks. See `Surnames`.
    due_at: int | None = None  # When Claude looks at the chat next.
    failures: int = 0  # Runs in a row without an answer.
    judged: str = ""  # The version of the chat that Claude has given its last answer for.
    card: Card | None = None
    learned: int = 0  # The memory has learned from the messages up to this one. See `raven/memory/learning.py`.
    fix: list[Edited] = []  # See `raven/memory/corrections.py`.
    fix_at: int = 0
    fix_failures: int = 0
    stickers: list[Sticker] = []  # The ones that the owner uses in this chat, the latest one first.
    # Messages of drafts, and nobody knows if they arrived. Until the owner looks at the chat.
    maybe_sent: list[str] = []
