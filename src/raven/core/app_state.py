"""What the app keeps that is about no single chat: one small file, `app.json`."""

import secrets
from enum import StrEnum
from pathlib import Path
from typing import Any

from raven.core.redaction import Surnames
from raven.core.storage import Record, StateFile


class Connection(Record):
    """The connection to the owner's account. Its id can change when they change the settings of the bot. So ask for it
    at the time of a call, and never store it anywhere else."""

    id: str
    is_enabled: bool
    can_reply: bool = False
    can_read: bool = False  # Mark messages as read. The bot gets new messages without any right.


class LastError(Record):
    code: str
    name: str
    at: int


class Step(StrEnum):
    """The step of the welcome that a new owner sees. See `pages/welcome.py`."""

    NONE = "none"  # They have just paired, and the welcome hasn't come yet.
    CONNECT = "connect"
    RIGHT = "right"  # The bot is connected, but without the right to reply.
    DRAFT = "draft"


class State(Record):
    secret: str  # Makes the codes of the chats in the log, and the marks of surnames.
    owner: int | None = None  # Their account, once they have paired. It is also the id of their chat with the bot.
    owners_surnames: list[str] = []  # As marks.
    connection: Connection | None = None
    welcome: Step | None = None  # None once the first draft was there, and for an owner from before the welcome.
    first_start_at: int = 0  # When the app first looked at its chats. See `Replies.look_at_start`.
    next_update: int = 0  # The first update that Telegram should give now. With 0, all that it still has.
    read_at: int = 0  # When that number was right.
    places: dict[str, int] = {}  # The message of the bot chat that has a place, such as the menu.
    bot: str = ""  # The username of the bot, for a link that opens this chat.
    to_delete: list[int] = []  # Messages of the bot chat that must go, and Telegram hasn't taken it yet.
    cleared: int = 0  # `/clear` has dealt with the messages of the bot chat up to this one,
    clearing: tuple[int, int] | None = None  # and these are still to delete: the first and the last one.
    last_error: LastError | None = None
    owner_at: int = 0  # When the owner last sent or tapped something in the bot chat.
    digest_at: int = 0  # When the last digest was dealt with. For a late one, the end of the day that it was for.
    trouble: str = ""  # Why no run of Claude can succeed, if the owner has the message about it.
    trouble_at: int = 0  # When they got that message.
    disconnected_told_at: int = 0  # When they last got the message that the bot is disconnected. 0 once it is over.


class AppState(StateFile[State]):
    def __init__(self, data: Path) -> None:
        super().__init__(data / "app.json", State(secret=secrets.token_hex(16)))
        if not self._path.exists():
            self.change()  # The secret must be the same from now on.

    def know_owner(self, user: dict[str, Any]) -> None:
        """Learn the owner's surname, from wherever Telegram says it, so that it is removed from all texts."""
        marks = {*self.now.owners_surnames, *Surnames(self.now.secret).marks(user.get("last_name") or "")}
        if len(marks) > len(self.now.owners_surnames):
            self.change(owners_surnames=sorted(marks))
