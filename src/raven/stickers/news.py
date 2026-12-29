"""The one message about the packs that the owner has just given the bot: which ones it has now, and which it couldn't
get."""

from collections.abc import Callable
from typing import Any

from raven.core.clock import MINUTE
from raven.stickers.stickers import News, NotAdded, Stickers
from raven.telegram.bot_chat import PACKS, BotChat
from raven.telegram.rich_text import RichText, bold, lines, paragraphs, title

TOGETHER = 10 * MINUTE  # A pack that comes within this time after the one before is in the same message.
ROOM = 3500  # Telegram takes 4096.
TITLE = "Your sticker packs"
WHAT_NOW = (
    "I can use them in every chat now. I'm looking at each sticker once, so I know what's on it. That can take a few "
    "minutes. To see or remove a pack, open /stickers."
)
WHY_NOT = {
    NotAdded.NO_PACK: "it isn't in a pack, so there is nothing I can add.",
    NotAdded.NOT_THERE: "Telegram doesn't have this pack any more.",
    NotAdded.NO_ANSWER: "Telegram didn't answer. Send me the sticker again.",
    NotAdded.NOTHING_IN_IT: "there is no sticker in it that I can send.",
}


class StickerNews:
    """What it says is on the disk first, and `show_waiting` then brings it to the owner. So a stop loses nothing, and
    ten packs at once are one message."""

    def __init__(self, stickers: Stickers, bot_chat: BotChat, clock: Callable[[], float]) -> None:
        self._stickers = stickers
        self._bot_chat = bot_chat
        self._clock = clock

    def on_sticker(self, own: int, sticker: dict[str, Any]) -> None:
        """The owner sent this one to the bot. It goes once its pack is there, and stays if something went wrong."""
        now = self._stickers.state.now
        if now.news and not now.news_waits and now.news[-1].at <= self._clock() - TOGETHER:
            self._bot_chat.empty(PACKS)
            self._stickers.state.change(news=[])
        if self._stickers.add_pack(sticker):
            self._bot_chat.discard([own])

    def on_removed(self) -> None:
        """The message no longer names a pack that the owner has removed."""
        if news := self._stickers.state.now.news:
            self._bot_chat.correct(PACKS, _text(news))
        else:
            self._bot_chat.empty(PACKS)

    def show_waiting(self) -> None:
        now = self._stickers.state.now
        if not now.news_waits:
            return
        if now.news:
            self._bot_chat.put_again(PACKS, _text(now.news))
        self._stickers.state.change(news_waits=False)


def _text(news: list[News]) -> RichText:
    """If there are too many, the oldest ones are only counted."""
    left_out = 0
    while (text := _with_all(news[left_out:], left_out)).units > ROOM:
        left_out += 1
    return text


def _with_all(news: list[News], left_out: int) -> RichText:
    added = [f"{each.title}, {count_of(each.count)}" for each in news if each.why_not is None]
    failed = [f"{_name(each)}: {WHY_NOT[each.why_not]}" for each in news if each.why_not]
    return paragraphs(
        title(TITLE),
        lines(bold("Added"), *added) if added else None,
        lines(bold("Not added"), *failed) if failed else None,
        f"And {left_out} more before these." if left_out else None,
        WHAT_NOW if added else None,
    )


def _name(news: News) -> str:
    return f"The sticker {news.pack}".strip() if news.why_not is NotAdded.NO_PACK else news.title


def count_of(stickers: int) -> str:
    return f"{stickers} sticker{'' if stickers == 1 else 's'}"
