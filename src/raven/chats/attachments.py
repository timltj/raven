"""Attachments, as Telegram describes them in a message.

All of it is from a stranger, also the name and the size. So the name is only shown, and never a part of a path, and
`attachment_errors.py` looks at the content itself before anything uses it.
"""

from collections.abc import Callable
from typing import Any

from raven.chats.state import File, Message
from raven.core.events import FileKind

MOST_BYTES = 20 * 1024 * 1024  # Telegram gives a bot no larger file.
MOST_NAME = 100
MOST_NUMBER = 10**12  # Of seconds or bytes. A real one is far below.
# What Telegram calls them. A GIF is also there as a document, so it comes first.
KINDS = {
    "photo": FileKind.PHOTO,
    "animation": FileKind.GIF,
    "sticker": FileKind.STICKER,
    "video_note": FileKind.VIDEO_MESSAGE,
    "video": FileKind.VIDEO,
    "voice": FileKind.VOICE_MESSAGE,
    "audio": FileKind.SONG,
    "document": FileKind.FILE,
}
# What the text of a message calls them, such as "[photo]". See `message_handler.py`, and `page.py` of the import.
KINDS_WITH_LABEL = (
    FileKind.PHOTO,
    FileKind.GIF,
    FileKind.VIDEO_MESSAGE,
    FileKind.VIDEO,
    FileKind.VOICE_MESSAGE,
    FileKind.FILE,
)
LABELS = {f"[{kind.in_words}]": kind for kind in KINDS_WITH_LABEL} | {"[audio]": FileKind.SONG}
STICKER_LABEL = "[sticker "


def file_in(message: dict[str, Any], redact: Callable[[str], str]) -> File | None:
    """The attachment of a message. None if there is none, or if it is no file, such as a place or a poll."""
    if (name := next((each for each in KINDS if message.get(each)), None)) is None:
        return None
    found, kind = message[name], KINDS[name]
    if kind is FileKind.PHOTO:
        found = max(found, key=lambda size: size.get("width", 0) * size.get("height", 0))
    if "file_id" not in found:
        return None
    if kind is FileKind.STICKER and found.get("is_animated"):
        kind = FileKind.ANIMATED_STICKER
    elif kind is FileKind.STICKER and found.get("is_video"):
        kind = FileKind.VIDEO_STICKER

    def text(field: str) -> str:
        return redact(" ".join((found.get(field) or "").split()))[:MOST_NAME]

    size = _number(found.get("file_size"))
    return File(
        id=found["file_id"],
        same=found.get("file_unique_id") or "",
        kind=kind,
        name=text("file_name"),
        too_large=size > MOST_BYTES,
        size=size,
        seconds=_number(found.get("duration")),
        title=text("title"),
        artist=text("performer"),
        preview=(found.get("thumbnail") or {}).get("file_id") or "",
    )


def file_of(message: Message, first_start_at: int) -> File | None:
    """The attachment of a stored message. One from before the first start of the app can have only its label. A later
    one always knows its own, so if someone types "[photo]", it stays a text."""
    return message.file or (_from_label(message.text) if message.at < first_start_at else None)


def _from_label(text: str) -> File | None:
    """An attachment of which only the label is here. Nobody can open it."""
    label, end, _ = text.partition("]")
    kind = FileKind.STICKER if end and label.startswith(STICKER_LABEL) else LABELS.get(label + end)
    return File(id="", same="", kind=kind) if kind else None


def _number(given: Any) -> int:
    return given if isinstance(given, int) and 0 < given < MOST_NUMBER else 0


def in_words(message: dict[str, Any]) -> str:
    """What a contact, a place or a poll says. A phone number is never in it, and the surname of a contact neither."""
    if contact := message.get("contact"):
        return str(contact.get("first_name") or "")
    if venue := message.get("venue"):
        return ", ".join(filter(None, (venue.get("title"), venue.get("address"))))
    if poll := message.get("poll"):
        return " / ".join([poll.get("question") or "", *(each.get("text") or "" for each in poll.get("options") or [])])
    return ""


def length(seconds: float) -> str:
    """Such as "0:42", as Telegram shows it."""
    minutes, rest = divmod(int(seconds), 60)
    return f"{minutes}:{rest:02}" if minutes < 60 else f"{minutes // 60}:{minutes % 60:02}:{rest:02}"


def size_in_words(size: int) -> str:
    return f"{size / 1024**2:.1f} MB" if size >= 1024**2 else f"{max(1, size // 1024)} kB"


def for_claude(file: File) -> dict[str, str]:
    """What Telegram says about an attachment, without its numbers there."""
    found = {"kind": file.kind.value, "name": file.name, "title": file.title, "artist": file.artist}
    found["length"] = length(file.seconds) if file.seconds else ""
    found["size"] = size_in_words(file.size) if file.size else ""
    return {name: value for name, value in found.items() if value}
