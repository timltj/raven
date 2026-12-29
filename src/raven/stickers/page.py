"""`/stickers`: the packs that the owner gave the bot, a page for each of them, and the way to remove one. All of it is
one message, which changes with each tap, as for `/memory`."""

from raven.core.events import Button
from raven.stickers.descriptions import StickerDescriptions
from raven.stickers.news import StickerNews, count_of
from raven.stickers.stickers import Pack, Stickers
from raven.telegram.bot_chat import MENU, PACK_LINK, BotChat
from raven.telegram.pagination import MOST, TO_HELP, arrows, one_page
from raven.telegram.rich_text import lines, paragraphs, title

HOW_TO_ADD = "Send me a sticker, and I'll add the whole pack that it's from."
YOURS = lines(
    title("Sticker packs"),
    "Tap a pack to open or remove it. The numbers say how many of its stickers I've looked at.",
    HOW_TO_ADD,
)
NONE = lines(title("No sticker packs yet"), HOW_TO_ADD)
WHAT_REMOVE_DOES = (
    "I won't put its stickers in new drafts any more. If you've used one in a chat yourself, I may still suggest it there. "
    "If you want the pack back later, I have to look at all of them again."
)
GONE = "This pack is gone."
REMOVED = "Removed."


class StickerPage:
    def __init__(self, stickers: Stickers, looks: StickerDescriptions, news: StickerNews, bot_chat: BotChat) -> None:
        self._stickers = stickers
        self._looks = looks
        self._news = news
        self._bot_chat = bot_chat

    def show(self) -> None:
        self._list(0, None)

    def on_list(self, values: list[str], message: int) -> str:
        self._list(int(values[0]), message)
        return ""

    def on_open(self, values: list[str], message: int) -> str:
        if (pack := self._find(values[0])) is None:
            return GONE
        its_page = self._stickers.packs().index(pack) // MOST
        rows = [
            [("Open in Telegram", PACK_LINK + pack.name)],
            [("Remove", f"{Button.REMOVE}:{pack.id}")],
            [("‹ All packs", f"{Button.PACKS}:{its_page}")],
        ]
        self._bot_chat.put(MENU, paragraphs(title(pack.title), self._looked_at(pack)), rows, message=message)
        return ""

    def on_ask(self, values: list[str], message: int) -> str:
        if (pack := self._find(values[0])) is None:
            return GONE
        rows = [
            [("Remove", f"{Button.REMOVE_YES}:{pack.id}")],
            [("‹ Cancel", f"{Button.PACK}:{pack.id}")],
        ]
        self._bot_chat.put(MENU, lines(title(f"Remove {pack.title}?"), WHAT_REMOVE_DOES), rows, message=message)
        return ""

    def on_remove(self, values: list[str], message: int) -> str:
        if (pack := self._find(values[0])) is None:
            return GONE
        its_page = self._stickers.packs().index(pack) // MOST
        self._stickers.remove(pack)
        self._list(its_page, message)
        self._news.on_removed()
        return REMOVED

    def _find(self, pack: str) -> Pack | None:
        return next((each for each in self._stickers.packs() if each.id == pack), None)

    def _list(self, page: int, message: int | None) -> None:
        packs = self._stickers.packs()
        shown, page, count = one_page(packs, page)
        rows = [
            [(f"{each.title}, {each.looked_at} of {len(each.files)}", f"{Button.PACK}:{each.id}")] for each in shown
        ]
        rows += [*arrows(page, count, Button.PACKS), TO_HELP]
        self._bot_chat.put(MENU, YOURS if packs else NONE, rows, message=message)

    def _looked_at(self, pack: Pack) -> str:
        count = len(pack.files)
        if pack.looked_at == count:
            return f"I've looked at all of its {count_of(count)}." if count > 1 else "I've looked at its one sticker."
        so_far = f"I've looked at {pack.looked_at} of its {count_of(count)}."
        if any(each.file in pack.files for each in self._looks.waiting()):
            return f"{so_far} I haven't got to the others yet."
        return f"{so_far} I couldn't tell what is on the others, so I only go by their emoji."
