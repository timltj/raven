"""Brings the attachments of messages from the export into the folder of their chat, where they stay.

    file, count = bring(export.sealed, chats, chat, number, dialog.attachments[number])

The file goes into `Message.file`, and the counts of all are added up for the owner. It needs nothing else of the import, so
a step that only adds attachments to messages that are there can use it alone.

An attachment is from a stranger. Here nothing opens one: it is stored as it is, under a name that is made of numbers. The
agent opens it as any other, when Claude needs it.
"""

from raven.chats.attachments import MOST_BYTES, MOST_NAME, size_in_words
from raven.chats.imported_attachments import put
from raven.chats.state import File
from raven.chats.store import ChatStore
from raven.core.events import FileIs, FileKind
from raven.core.storage import Record
from raven_agent.storage.opener import what_is
from raven_import.decryption import EncryptedExport, Entry
from raven_import.export import Attachment

MOST_PREVIEW = 1 << 20  # Bytes. A real one has a few thousand.
ONLY_SOUND = {FileKind.VOICE_MESSAGE, FileKind.SONG}  # Nobody can listen to it, so its length and its title are enough.


class Count(Record):
    """What the owner hears about the attachments: only numbers."""

    stored: int = 0
    size: int = 0  # Bytes on the disk, with the previews.
    left_out: int = 0
    too_large: int = 0
    damaged: int = 0
    sounds: int = 0

    def __add__(self, other: Count) -> Count:
        return Count(**{name: value + getattr(other, name) for name, value in self})

    def __str__(self) -> str:
        parts = [f"{self.stored} attachments are stored" + (f", with {size_in_words(self.size)}" if self.size else "")]
        for count, what in (
            (self.left_out, "are not in the export, because Telegram left them out"),
            (self.too_large, "stay out, because they are larger than 20 MB"),
            (self.damaged, "stay out, because they are damaged in the export"),
            (self.sounds, "are voice messages or songs, which nobody can listen to here"),
        ):
            parts += [f"{count} {what}"] if count else []
        return ". ".join(parts) + "."


def size_of(found: Attachment) -> int:
    """So many bytes `bring` stores at most, as the list of the export says."""
    if found.kind in ONLY_SOUND:
        return 0
    its = found.file.size if found.file and found.file.size <= MOST_BYTES else 0
    return its + (found.preview.size if found.preview and found.preview.size <= MOST_PREVIEW else 0)


def bring(sealed: EncryptedExport, chats: ChatStore, chat: int, number: int, found: Attachment) -> tuple[File, Count]:
    """Store the attachment of a message of this chat. The `File` describes it, also if it isn't there."""

    def text(value: str) -> str:
        return chats.redact(chat, " ".join(value.split()))[:MOST_NAME]

    def store(content: bytes | None, is_preview: bool = False) -> str:
        return "" if content is None else put(chats.folder(chat), number, content, is_preview)

    about = File(
        id="",
        same="",
        kind=found.kind,
        name=text(found.title) if found.kind is FileKind.FILE else "",
        title=text(found.title) if found.kind is FileKind.SONG else "",
        size=found.file.size if found.file else 0,
        too_large=found.file is not None and found.file.size > MOST_BYTES,
        seconds=found.seconds,
    )
    if found.kind in ONLY_SOUND:
        return about, Count(sounds=1)
    content = _content(sealed, found.file, MOST_BYTES)
    small = None if content and found.kind is FileKind.PHOTO else _content(sealed, found.preview, MOST_PREVIEW)
    if content and found.kind is FileKind.STICKER:
        about = about.with_new(kind=_kind_of_sticker(content))
    count = Count(
        stored=content is not None,
        size=len(content or b"") + len(small or b""),
        left_out=found.file is None,
        too_large=about.too_large,
        damaged=content is None and found.file is not None and not about.too_large,
    )
    return about.with_new(id=store(content), preview=store(small, is_preview=True)), count


def _content(sealed: EncryptedExport, file: Entry | None, most: int) -> bytes | None:
    return sealed.content(file, most) if file else None


def _kind_of_sticker(content: bytes) -> FileKind:
    """The page doesn't say it. A drawing in motion is in a form that only Telegram can show."""
    is_a = what_is(content)
    kinds = {FileIs.IMAGE.value: FileKind.STICKER, FileIs.VIDEO.value: FileKind.VIDEO_STICKER}
    return kinds.get(is_a[0], FileKind.ANIMATED_STICKER) if is_a else FileKind.ANIMATED_STICKER
