"""The stickers that a draft can have, and what is on them.

A sticker that the owner uses in a chat is known in that chat only. A pack that they gave the bot is for all chats, and
Claude has looked at its stickers (`descriptions.py`). For a draft it chooses one by that. The app finds the sticker
only here, so Claude can't name any other one.
"""

from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from enum import StrEnum
from hashlib import blake2b
from pathlib import Path
from typing import Any

from raven.agent.traces.deletion import Deletion
from raven.chats.attachments import file_in
from raven.chats.state import File, Sticker, label
from raven.chats.store import ChatStore
from raven.core import events as E
from raven.core.clock import MINUTE
from raven.core.emoji import plain
from raven.core.log import Log
from raven.core.sanitize import to_json
from raven.core.storage import Record, StateFile
from raven.telegram.api import Telegram, TelegramError, TelegramRejectedError

Json = dict[str, Any]

KEPT = 50  # So many of the latest ones that they used in a chat.
RETRY = 5 * MINUTE  # For the titles.


class NotAdded(StrEnum):
    """Why the bot doesn't have a pack that the owner gave it."""

    NO_PACK = "no_pack"
    NOT_THERE = "not_there"
    NO_ANSWER = "no_answer"
    NOTHING_IN_IT = "nothing_in_it"


class News(Record):
    """What became of one sticker that the owner sent to the bot."""

    pack: str  # Telegram's name of it. For a sticker without a pack, its emoji.
    title: str
    at: int
    count: int = 0  # Its stickers.
    why_not: NotAdded | None = None


class Packs(Record):
    packs: dict[str, list[Sticker]] = {}  # By Telegram's name of the pack.
    titles: dict[str, str] = {}  # The names that the owner knows. A pack from before version 4 has none at first.
    news: list[News] = []  # What the one message about new packs says. See `news.py`.
    news_waits: bool = False  # The owner doesn't have all of it yet.
    # Both by `Sticker.file`, because a sticker can be in several packs, and stays the same when its pack changes.
    shows: dict[str, str] = {}  # What Claude saw on it.
    tries: dict[str, int] = {}  # So many runs began to look at it. See `descriptions.py`.


@dataclass(frozen=True)
class Pack:
    id: str  # Short, because Telegram's name of a pack can be too long for the data of a button.
    name: str  # Telegram's.
    title: str
    files: frozenset[str]  # Each `Sticker.file` in it.
    looked_at: int  # How many of them have a description.


@dataclass(frozen=True)
class All:
    """All stickers of the owner, for the conversation."""

    made_of: tuple[object, ...] = ()  # To see if it is still right.
    by_id: Mapping[str, Sticker] = field(default_factory=dict)
    files: Mapping[int, File] = field(default_factory=dict)  # By the id as a number.
    listed: str = ""  # One line of JSON for each.


class Stickers:
    def __init__(
        self,
        data: Path,
        chats: ChatStore,
        telegram: Telegram,
        forgotten: Deletion,
        clock: Callable[[], float],
        log: Log,
    ) -> None:
        self.state = StateFile(data / "shared/stickers.json", Packs())
        self._chats = chats
        self._telegram = telegram
        self._forgotten = forgotten
        self._clock = clock
        self._log = log
        self._all = All()
        self._titles_at = 0  # When to ask Telegram for them again.
        if self.state.was_damaged:
            log.event(E.FILE_DAMAGED)

    def owner_used(self, chat: int, sticker: Json) -> None:
        """The owner sent it themselves in this chat."""
        if new := _read(sticker):
            others = [each for each in self._chats.state(chat).stickers if each.file != new.file]
            self._chats.change(chat, stickers=[new, *others][:KEPT])

    def add_pack(self, sticker: Json) -> bool:
        """The owner sent it to the bot, so that the bot can use its pack. If the bot has the pack already, it takes the
        pack as it is now, and tries once more to see the stickers that nobody could describe. If Telegram doesn't give
        it then, the pack stays as it was. False if the bot doesn't have the pack."""
        name: str = sticker.get("set_name") or ""
        if not name:
            return self._not_added(sticker.get("emoji") or "", "", NotAdded.NO_PACK)
        known = self.state.now.titles.get(name, name)
        try:
            pack = self._telegram.call("getStickerSet", name=name)
        except TelegramError as error:
            return self._not_added(name, known, NotAdded.NOT_THERE if _is_gone(error) else NotAdded.NO_ANSWER)
        its_title = _title(pack) or name
        # Only an account with Premium can send one with `premium_animation`.
        found = [new for each in pack.get("stickers", []) if "premium_animation" not in each and (new := _read(each))]
        if not found:
            return self._not_added(name, its_title, NotAdded.NOTHING_IN_IT)
        now = self.state.now
        packs = {**now.packs, name: found}
        there, new_here = _files(packs), {each.file for each in found}
        self._forget(now.packs, packs)
        self.state.change(
            packs=packs,
            titles={**now.titles, name: its_title},
            news=self._news_with(News(pack=name, title=its_title, at=int(self._clock()), count=len(found))),
            news_waits=True,
            shows={file: text for file, text in now.shows.items() if file in there},
            tries={file: tries for file, tries in now.tries.items() if file in there - new_here},
        )
        self._log.event(E.PACK_ADDED, stickers=len(found))
        return True

    def packs(self) -> list[Pack]:
        """The latest one first."""
        now = self.state.now
        found = []
        for name, stickers in reversed(now.packs.items()):
            files = frozenset(each.file for each in stickers)
            its_title = now.titles.get(name, name)
            found.append(Pack(_short(name), name, its_title, files, len(files & now.shows.keys())))
        return found

    def remove(self, pack: Pack) -> None:
        """No new draft can have one of its stickers, and nobody looks at them any more. Of what is known about them, only
        that stays which another pack needs. A card that waits has its sticker in its own chat, and so do the ones that
        the owner used there."""
        now = self.state.now
        packs = {name: stickers for name, stickers in now.packs.items() if name != pack.name}
        there = _files(packs)
        self._forget(now.packs, packs)
        self.state.change(
            packs=packs,
            titles={name: text for name, text in now.titles.items() if name != pack.name},
            news=[each for each in now.news if each.pack != pack.name],
            shows={file: text for file, text in now.shows.items() if file in there},
            tries={file: tries for file, tries in now.tries.items() if file in there},
        )
        self._log.event(E.PACK_REMOVED, stickers=len(pack.files))

    def _forget(self, before: dict[str, list[Sticker]], now: dict[str, list[Sticker]]) -> None:
        """What was on a sticker that goes can be in the trace of every run that looked at it or could choose it. Call it before
        the packs change."""
        if _files(before) - _files(now):
            self._forgotten.everything()

    def learn_titles(self) -> None:
        """For the packs from before version 4. It asks only for the title, and the stickers stay as they are."""
        now = self.state.now
        missing = [name for name in now.packs if name not in now.titles]
        if not missing or self._clock() < self._titles_at:
            return
        found = {}
        for name in missing:
            try:
                found[name] = _title(self._telegram.call("getStickerSet", name=name)) or name
            except TelegramError as error:
                if not _is_gone(error):
                    self._titles_at = int(self._clock()) + RETRY
                    break
                found[name] = name  # Telegram doesn't have the pack any more.
        if found:
            self.state.change(titles={**now.titles, **found})

    def _not_added(self, pack: str, its_title: str, why: NotAdded) -> bool:
        if why is not NotAdded.NO_PACK:
            self._log.event(E.PACK_REFUSED)
        here = self.state.now.packs.get(pack, [])
        news = News(pack=pack, title=its_title, at=int(self._clock()), count=len(here), why_not=None if here else why)
        self.state.change(news=self._news_with(news), news_waits=True)
        return bool(here)

    def _news_with(self, new: News) -> list[News]:
        """What is new about a pack takes the place of what was there about it."""
        return [*(each for each in self.state.now.news if each.pack != new.pack), new]

    def for_claude(self, chat: int) -> dict[str, list[str]]:
        """The emojis to choose from. Empty if there is no sticker."""
        here = [each.emoji for each in self._chats.state(chat).stickers]
        others = [each.emoji for each in self.in_packs() if each.emoji not in here]
        if not here and not others:
            return {}
        return {"owner_uses_here": [*dict.fromkeys(here)], "others": [*dict.fromkeys(others)]}

    def listed(self, chat: int) -> str:
        """Each sticker that this chat can have, with what is on it: one line of JSON for each. Empty if Claude has
        looked at none of them, because then the emojis say as much."""
        here, shows = {each.file for each in self._chats.state(chat).stickers}, self.state.now.shows
        known = {each.file: each for each in self._known(chat)}  # Each one once.
        if not known.keys() & shows.keys():
            return ""
        return "".join(
            to_json(
                {
                    "id": _id(each),
                    "emoji": each.emoji,
                    **({"owner_uses_here": True} if each.file in here else {}),
                    **_shows(shows, each),
                }
            )
            + "\n"
            for each in known.values()
        )

    def all(self) -> All:
        now, used = self.state.now, {chat: self._chats.state(chat).stickers for chat in self._chats.all()}
        if self._all.made_of == (made_of := (now, used)):
            return self._all
        found: dict[str, Sticker] = {}
        about: dict[str, Json] = {}
        for name, stickers in now.packs.items():
            its_title = self._chats.scrub_for_all(now.titles.get(name, name))
            for each in stickers:
                found[_id(each)] = each
                about.setdefault(_id(each), {"packs": []})["packs"].append(its_title)
        for chat, stickers in used.items():
            for each in stickers:
                found.setdefault(_id(each), each)
                about.setdefault(_id(each), {}).setdefault("used_in", []).append(chat)
        lines = (
            {"id": number, "emoji": each.emoji, **_shows(now.shows, each), **about[number]}
            for number, each in found.items()
        )
        self._all = All(
            made_of,
            found,
            {
                int(number, 16): File(id=each.id, same=each.file, kind=each.kind, preview=each.preview)
                for number, each in found.items()
            },
            "".join(f"{to_json(line)}\n" for line in lines),
        )
        return self._all

    def by_id(self, number: str) -> Sticker | None:
        return self.all().by_id.get(number)

    def of_telegram(self, sticker: Json) -> str:
        """Which one this is, for Claude. Empty if the owner has none like it."""
        its = self.by_id(_short(sticker.get("file_unique_id", "")))
        return self.in_words(its) if its else ""

    def find(self, chat: int, chosen: str) -> Sticker | None:
        """The one with this id. For an emoji, the one that they used last in this chat, or else the first one of a
        pack."""
        known, wanted = self._known(chat), plain(chosen)
        by_id = (each for each in known if _id(each) == wanted)
        by_emoji = (each for each in known if wanted and plain(each.emoji) == wanted)
        return next(by_id, None) or next(by_emoji, None)

    def in_words(self, sticker: Sticker) -> str:
        """It stands beside the owner's words, so it has only the id. What is on it is a stranger's text, in the file."""
        return f"{label(sticker.emoji)} {_id(sticker)}"

    def in_packs(self) -> list[Sticker]:
        return [each for pack in self.state.now.packs.values() for each in pack]

    def _known(self, chat: int) -> list[Sticker]:
        """All that a card of this chat can have."""
        return [*self._chats.state(chat).stickers, *self.in_packs()]


def _read(sticker: Json) -> Sticker | None:
    """None for a custom emoji or a mask, and for one that has no emoji, because Claude may have nothing else to choose it
    by."""
    file = file_in({"sticker": sticker}, lambda text: text)
    if file is None or sticker.get("type") != "regular" or not sticker.get("emoji"):
        return None
    return Sticker(id=file.id, file=file.same, emoji=sticker["emoji"], kind=file.kind, preview=file.preview)


def _shows(shows: dict[str, str], sticker: Sticker) -> dict[str, str]:
    return {"shows": shows[sticker.file]} if sticker.file in shows else {}


def _files(packs: dict[str, list[Sticker]]) -> set[str]:
    return {each.file for pack in packs.values() for each in pack}


def _is_gone(error: TelegramError) -> bool:
    """Telegram says that there is no such pack. After any other error, another try can help."""
    return isinstance(error, TelegramRejectedError) and error.code == 400


def _title(pack: Json) -> str:
    """On one line, because it stands in a list and on a button."""
    return " ".join((pack.get("title") or "").split())


def _id(sticker: Sticker) -> str:
    """Short, because Claude writes it. It stays the same when a pack changes, so an old one never means another
    sticker."""
    return _short(sticker.file)


def _short(name: str) -> str:
    return blake2b(name.encode(), digest_size=4).hexdigest()
