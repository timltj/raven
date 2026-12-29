"""What a card needs of the owner's stickers. `app.py` gives it."""

from typing import Protocol

from raven.chats.state import Sticker


class StickersOfOwner(Protocol):
    """See `Stickers`."""

    def for_claude(self, chat: int) -> dict[str, list[str]]: ...

    def listed(self, chat: int) -> str: ...

    def find(self, chat: int, chosen: str) -> Sticker | None: ...

    def in_words(self, sticker: Sticker) -> str: ...
