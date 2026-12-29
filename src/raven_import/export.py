"""What an export says about each private chat of the owner with one person.

An export has no sign for a group, a channel or a bot, so a chat counts only if the owner and exactly one other wrote in
it. It has the id of a person only with their photo, and only full names.
"""

import re
from collections import Counter
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from pathlib import Path

from raven.chats.state import Message
from raven.core.events import By, FileKind
from raven.message_handler import UNREADABLE
from raven_import.decryption import DAMAGED, WRONG, EncryptedExport, Entry, Folder
from raven_import.errors import RefusedError
from raven_import.html_parser import NO_PERSON, Page, Raw, RawChat

NO_OWNER = (
    "I can't tell which account in the export is yours. Make an export of all personal chats, and not of only one."
)


PREVIEW = re.compile(r"thumbs/thumb_([0-9]{1,19})_[0-9]+\.jpg")  # The number is the one of the message.
NO_NAME = {"File", "Audio"}  # The title of one that has none.


@dataclass(frozen=True)
class Owner:
    id: int  # 0 if the export doesn't have it.
    name: str  # Their full name.

    def wrote(self, message: Raw) -> bool:
        """The id decides. Telegram can have missed their photo in one of the chats, and then only the name is there."""
        return message.sender == self.id if message.sender and self.id else message.name == self.name


@dataclass(frozen=True)
class Attachment:
    """An attachment of a message in the export. The words are from a stranger, and still with private details."""

    kind: FileKind
    file: Entry | None  # None if Telegram left it out.
    preview: Entry | None
    title: str
    seconds: int


@dataclass(frozen=True)
class Dialog:
    id: int  # Of the person. 0 if the export doesn't have it.
    full_name: str
    messages: list[Message]  # The oldest first, and still with private details.
    attachments: dict[int, Attachment] = field(default_factory=dict)  # By the number of their message.


@dataclass(frozen=True)
class Export:
    end: int  # The time of the newest message. That is the closest thing to when it was made.
    owner: Owner
    dialogs: list[Dialog]
    sealed: EncryptedExport  # Has what is in the attachments.


def read_export(folder: Path, password: str) -> Export:
    """Read all of it, so that a damaged part is found before anything is stored."""
    sealed = EncryptedExport(folder, password)
    chats = [(_read(each), each.files) for each in sealed.chats()]
    messages = [each for chat, _ in chats for each in chat.messages]
    owner = _owner(chat for chat, _ in chats)
    dialogs = [dialog for chat, files in chats if (dialog := _dialog(chat, files, owner))]
    return Export(max(each.at for each in messages), owner, dialogs, sealed)


def _owner(chats: Iterable[RawChat]) -> Owner:
    """Who made the export. It doesn't say so, but a private chat has the name of the other person, so the one whose name
    it doesn't have is the owner. Someone else can look like that in a chat, but not in most of them."""
    found = Counter[Owner]()
    for chat in chats:
        writers = {Owner(each.sender, each.name) for each in chat.messages}
        others = [each for each in writers if each.name != chat.title]
        if len(writers) == 2 and len(others) == 1:
            found[others[0]] += 1
    names = Counter[str]()
    for owner, count in found.items():
        names[owner.name] += count
    first = names.most_common(2)
    if not first or len(first) == 2 and first[0][1] == first[1][1]:
        raise RefusedError(NO_OWNER)
    name = first[0][0]
    ids = Counter({owner.id: count for owner, count in found.items() if owner.name == name and owner.id > 0})
    return Owner(ids.most_common(1)[0][0] if ids else 0, name)


def _read(folder: Folder) -> RawChat:
    chat = RawChat()
    for page in folder.pages:
        try:
            parser = Page(chat)
            parser.feed(page)
            parser.close()
        except WRONG:
            raise RefusedError(DAMAGED) from None
    if not all(each.at for each in chat.messages):
        raise RefusedError(DAMAGED)
    return chat


def _dialog(chat: RawChat, files: Mapping[str, Entry], owner: Owner) -> Dialog | None:
    """None if it isn't between the owner and one person."""
    others = {(each.sender, each.name) for each in chat.messages if not owner.wrote(each)}
    if len(others) != 1 or not any(owner.wrote(each) for each in chat.messages):
        return None
    person, name = others.pop()
    # A group in which only one other wrote has a name of its own.
    if person == NO_PERSON or name != chat.title or name.casefold().endswith("bot"):
        return None
    messages = [_message(each, owner) for each in chat.messages]
    return Dialog(person, name, sorted(messages, key=lambda each: each.id), _attachments(chat, files))


def _attachments(chat: RawChat, files: Mapping[str, Entry]) -> dict[int, Attachment]:
    previews = {int(found[1]): file for path, file in files.items() if (found := PREVIEW.fullmatch(path))}
    return {
        each.number: Attachment(
            kind=each.file.kind,
            # If Telegram left out a video, its page has the path of the preview in this place.
            file=None if PREVIEW.fullmatch(each.file.path) else files.get(each.file.path),
            preview=previews.get(each.number),
            title="" if each.file.title in NO_NAME else each.file.title,
            seconds=each.file.seconds,
        )
        for each in chat.messages
        if each.file
    }


def _message(raw: Raw, owner: Owner) -> Message:
    label = raw.label or (raw.file.label if raw.file else "")
    return Message(
        id=raw.number,
        at=raw.at,
        by=By.OWNER if owner.wrote(raw) else By.PERSON,
        text=f"{label} {raw.text.strip()}".strip() or UNREADABLE,
        not_their_words=owner.wrote(raw) and raw.not_own_words,
    )
