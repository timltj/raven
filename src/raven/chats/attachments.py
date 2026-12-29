"""Why nobody can look at an attachment, in words for the owner and for Claude."""

from raven.chats.state import File
from raven.core.events import FileKind, NotOpened

WHY = {
    NotOpened.TOO_LARGE: "it is larger than 20 MB, and Telegram gives a bot no larger one.",
    NotOpened.GONE: "Telegram doesn't have it any more, or it isn't there.",
    NotOpened.NOT_EXPORTED: "it is from before I was connected, and Telegram gives me nothing older.",
    NotOpened.OTHER_KIND: "I don't know this kind of file, or it is damaged.",
    NotOpened.NO_ANSWER: "Telegram didn't answer in time.",
    NotOpened.DAMAGED: "it is damaged, or it takes too much to open it.",
    NotOpened.EMPTY: "nothing is in it.",
    NotOpened.LOCKED: "it has a password.",
    NotOpened.ONLY_SOUND: "I can't listen to sound.",
    NotOpened.NO_TIME: "there was not enough time, because I had others to open.",
    NotOpened.ZIP: "it is a zip file in a zip file.",
    NotOpened.NOT_TRIED: "there are too many files in there to open them all.",
    NotOpened.TOO_MANY: "there are more than I look at at once.",
    NotOpened.FAILED: "something went wrong with it.",
}
ONLY_IN_TELEGRAM = "only Telegram's apps can show it."


def in_words(file: File | None, why: NotOpened) -> str:
    """Why nobody can look at an attachment."""
    if file and file.kind is FileKind.ANIMATED_STICKER and why is NotOpened.OTHER_KIND:
        return ONLY_IN_TELEGRAM
    return WHY[why]
