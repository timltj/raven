"""One page with messages, as Telegram for Mac writes it. The parser runs no script.

Its source: https://github.com/TelegramOrg/telegram-macos/blob/master/packages/ChatExportUI/Sources/ChatExportUI/ChatExportHtmlWriter.swift
"""

import re
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import datetime
from html.parser import HTMLParser

from raven.chats.state import label
from raven.core.clock import to_seconds
from raven.core.events import FileKind

AUTHOR = re.compile(r"author_(\d+)\.")
# How Telegram for Mac packs an id: the lowest 32 bits, 3 bits for the kind of chat (0 for a person), then the rest. So
# an account below 2^32 looks the same.
# https://github.com/TelegramMessenger/Telegram-iOS/blob/master/submodules/Postbox/Sources/Peer.swift
LOW, KIND = 32, 3
NO_PERSON = -1  # In place of the id of a group or a channel.
VIA = re.compile(r"\s+via @\w+$")  # After the name, if a bot helped to make the message.
# What the app calls something that is neither a text nor an attachment.
LABELS = {"media_location": "location", "media_contact": "contact", "media_poll": "poll"}
# The classes of an attachment. Without a picture to show, and if the export doesn't have it, it is a `media_...`.
KINDS = {
    "photo_wrap": FileKind.PHOTO,
    "sticker_wrap": FileKind.STICKER,
    "video_file_wrap": FileKind.VIDEO,
    "animated_wrap": FileKind.GIF,
    "media_photo": FileKind.PHOTO,
    "media_voice_message": FileKind.VOICE_MESSAGE,
    "media_video": FileKind.VIDEO,
    "media_file": FileKind.FILE,
    "media_audio_file": FileKind.SONG,
}
BY_TITLE = {"GIF": FileKind.GIF, "Video message": FileKind.VIDEO_MESSAGE}  # Of a `media_video`.
NO_STICKER = "Sticker"  # The title of a `media_photo` that is one. Its emoji can stand after it.
ABOUT = ("title", "status", "video_duration")  # What else the page says about an attachment.
CALLED = {FileKind.SONG: "audio"}  # In the label, as in `message_handler.py`.
LENGTH = re.compile(r"(?:(\d{1,3}):)?(\d{1,2}):(\d{2})", re.ASCII)
# What a <div> can be for.
PLACES = ("text", "name", "from_name", "forwarded", *ABOUT)


def _person(packed: int) -> int:
    """The id of an account, as Telegram gives it to a bot."""
    if packed >> LOW & (1 << KIND) - 1:
        return NO_PERSON
    return packed >> LOW + KIND << LOW | packed & (1 << LOW) - 1


@dataclass
class RawFile:
    """What a page says about an attachment. All of it can be from a stranger."""

    shown_as: FileKind
    path: str  # In the folder of the chat. Empty if the export doesn't have the file.
    title: str = ""
    status: str = ""  # A length or a size, in words.
    video_duration: str = ""

    @property
    def kind(self) -> FileKind:
        if self.shown_as is FileKind.PHOTO and self.title.startswith(NO_STICKER):
            return FileKind.STICKER
        return BY_TITLE.get(self.title, self.shown_as) if self.shown_as is FileKind.VIDEO else self.shown_as

    @property
    def label(self) -> str:
        if self.kind is FileKind.STICKER and (emoji := self.title.removeprefix(NO_STICKER).strip()):
            return label(emoji)
        return f"[{CALLED.get(self.kind, self.kind.in_words)}]"

    @property
    def seconds(self) -> int:
        if (found := LENGTH.fullmatch(self.video_duration or self.status)) is None:
            return 0
        hours, minutes, seconds = (int(each or 0) for each in found.groups())
        return hours * 3600 + minutes * 60 + seconds


@dataclass
class Raw:
    """A message with all of its private details. It is never stored."""

    number: int
    sender: int = 0  # The id of the account, or NO_PERSON. Only the name of the profile photo has it: 0 without one.
    name: str = ""  # The full name of the sender.
    at: int = 0
    label: str = ""  # Such as "[photo]".
    text: str = ""
    file: RawFile | None = None
    not_own_words: bool = False  # Forwarded, or made with a bot.


@dataclass
class RawChat:
    title: str = ""
    messages: list[Raw] = field(default_factory=list)


class Page(HTMLParser):
    """Adds the messages of a page to its chat."""

    def __init__(self, chat: RawChat) -> None:
        super().__init__()
        self._chat = chat
        self._message: Raw | None = None
        self._divs: list[str] = []  # What each open <div> is for.
        self._name: str | None = None  # The name that is being read.
        self._asides = 0  # Open <span>s in that name that are not a part of it, such as a date.
        self._has_name = False  # Of the message. A later name in it is of someone else.

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        values = {name: value or "" for name, value in attrs}
        classes = values.get("class", "").split()
        if tag == "div":
            self._divs.append(_place(classes))
            if "message" in classes:
                self._start(values, classes)
            if self._divs[-1] == ("from_name" if self._message else "name"):
                self._name, self._asides = "", 0
        if tag == "span" and self._name is not None and (self._asides or "details" in classes):
            self._asides += 1
        if self._message is None:
            return
        is_forwarded = "forwarded" in self._divs
        self._message.not_own_words |= is_forwarded or "forwarded_from" in classes
        is_photo = tag == "img" and "userpic" in classes and not is_forwarded
        if is_photo and (author := AUTHOR.search(values.get("src", ""))):
            self._message.sender = self._message.sender or _person(int(author[1]))
        if "date" in classes and not is_forwarded and not self._message.at:
            time = datetime.strptime(values.get("title", ""), "%d %B %Y, %H:%M:%S")
            self._message.at = to_seconds(time)
        if tag == "br" and "text" in self._divs:
            self._message.text += "\n"
        if name := next((LABELS[each] for each in classes if each in LABELS), ""):
            self._message.label = f"[{name}]"
        if self._message.file is None and (kind := next((KINDS[each] for each in classes if each in KINDS), None)):
            kind = FileKind.VIDEO_MESSAGE if "round" in classes else kind
            self._message.file = RawFile(kind, values.get("href", ""))

    def _start(self, values: dict[str, str], classes: list[str]) -> None:
        self._message = None
        if "default" not in classes:
            return  # A day, a call and so on.
        self._message = Raw(int(values["id"].removeprefix("message")))
        self._has_name = "joined" in classes
        if self._has_name:  # It has no sender of its own. The first one of a page can go on from the page before.
            before = self._chat.messages[-1]
            self._message.sender, self._message.name = before.sender, before.name
        self._chat.messages.append(self._message)

    def handle_endtag(self, tag: str) -> None:
        if tag == "span" and self._asides:
            self._asides -= 1
        if tag == "div" and self._divs and self._divs.pop() in ("name", "from_name") and self._name is not None:
            self._end_name(self._name.strip())
            self._name = None

    def _end_name(self, name: str) -> None:
        if self._message is None:
            self._chat.title = self._chat.title or name
        elif not self._has_name and "forwarded" not in self._divs:
            self._has_name = True
            self._message.name = VIA.sub("", name)
            self._message.not_own_words |= self._message.name != name

    def handle_data(self, data: str) -> None:
        if self._name is not None:
            if not self._asides:
                self._name += data
        elif self._message and "text" in self._divs:
            self._message.text += data
        elif self._message and self._message.file and self._divs and (place := self._divs[-1]) in ABOUT:
            its = self._message.file
            setattr(its, place, f"{getattr(its, place)}{data}".strip())


def _place(classes: Sequence[str]) -> str:
    return next((each for each in PLACES if each in classes), "")
