"""What the owner hears about an attachment that Raven can't look at: one that they send to the bot, or one that Claude asked
for. It comes from the app and not from Claude, so that they surely hear it.
"""

from collections.abc import Sequence
from typing import Any

from raven.chats.attachment_errors import in_words
from raven.chats.attachments import file_in, length
from raven.chats.state import File
from raven.chats.store import UNKNOWN, ChatStore
from raven.core.events import FileKind, NotOpened
from raven_interface.attachments import OWN

YOURS, IN_A_CHAT = "the file that you sent", "{kind} in {name}'s chat"
NOT_OPENED = "I couldn't open {file}: {why}"
WHAT_HELPS = {
    NotOpened.TOO_LARGE: "Send me a smaller copy, and I'll look at it.",
    NotOpened.GONE: "If you still have it, send it to me here.",
    NotOpened.NOT_EXPORTED: "Forward it to me here, and I'll look at it.",
    NotOpened.OTHER_KIND: "A screenshot or a PDF of it would work.",
    NotOpened.DAMAGED: "A screenshot or a PDF of it would work.",
    NotOpened.LOCKED: "Send me a copy without the password.",
    NotOpened.NO_ANSWER: "Please ask again.",
    NotOpened.NO_TIME: "Ask for it alone, and I'll try again.",
    NotOpened.FAILED: "Please ask again.",
}
STICKERS = (FileKind.STICKER, FileKind.VIDEO_STICKER, FileKind.ANIMATED_STICKER)
SCREENSHOT = "Send me a screenshot of it, and I'll look at that."  # A sticker itself only brings its pack.
STICKER_HELPS = {
    NotOpened.GONE: SCREENSHOT,
    NotOpened.NOT_EXPORTED: SCREENSHOT,
    NotOpened.OTHER_KIND: SCREENSHOT,
    NotOpened.DAMAGED: SCREENSHOT,
}
NO_VOICE, ITS_LENGTH = "I can't listen to voice messages.", " {which} is {length} long."
YOUR_VOICE, VOICE_IN_A_CHAT = "Yours", "The one in {name}'s chat"
OTHER_CONTENT = "I can look at photos, stickers, videos, documents and zip files, but not at this."


class NotTakenError(Exception):
    """Raven can't look at what the owner sent. The text is for them."""


def take(message: dict[str, Any], chats: ChatStore) -> File:
    """The attachment that the owner sent to the bot."""
    file = file_in(message, chats.scrub_for_all)
    if file is None:
        raise NotTakenError(OTHER_CONTENT)
    if file.kind is FileKind.VOICE_MESSAGE:
        raise NotTakenError(_no_voice(YOUR_VOICE, file.seconds))
    if file.too_large and not file.preview:
        raise NotTakenError(_not_opened(YOURS, file, NotOpened.TOO_LARGE))
    return file


def problems(found: Sequence[tuple[int, File | None, NotOpened]], chats: ChatStore) -> str:
    """Why the owner may get no full answer. Each one has its chat, or `OWN`."""
    lines = []
    for chat, file, why in found:
        name = chats.name(chat) if chats.exists(chat) else UNKNOWN
        if file and file.kind is FileKind.SONG and (file.title or file.seconds):
            continue  # What Telegram says about a song is all that anyone wants to know.
        if file and file.kind is FileKind.VOICE_MESSAGE:
            lines.append(_no_voice(VOICE_IN_A_CHAT.format(name=name), file.seconds))
            continue
        called = YOURS if chat == OWN else IN_A_CHAT.format(kind=_with_article(file), name=name)
        lines.append(_not_opened(called, file, why))
    return "\n".join(dict.fromkeys(lines))


def _with_article(file: File | None) -> str:
    kind = (file.kind if file else FileKind.FILE).in_words
    return f"{'an' if kind[0] in 'aeiou' else 'a'} {kind}"


def _no_voice(which: str, seconds: int) -> str:
    return NO_VOICE + (ITS_LENGTH.format(which=which, length=length(seconds)) if seconds else "")


def _not_opened(called: str, file: File | None, why: NotOpened) -> str:
    """The reason, and what the owner can do about it, if anything."""
    helps = WHAT_HELPS.get(why, "")
    if file and file.kind in STICKERS:  # Nobody has another copy of one.
        helps = STICKER_HELPS.get(why, helps)
    return " ".join(filter(None, (NOT_OPENED.format(file=called, why=in_words(file, why)), helps)))
