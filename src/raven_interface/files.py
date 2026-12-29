"""How an attachment gets to the agent. Only the bot can download from Telegram, and the address of a download has its token
in it, so what goes over is the bytes.

    PUT    /files/<chat>/<message>   one line with a `FileGiven`, and then the bytes; the answer is a `FileOpened`
    DELETE /files/<chat>/<message>   the message changed or is gone, so what was opened of it goes

Both can come again, and then change nothing. The words for a reason are the ones of `NotOpened` in the bot.
"""

from raven_interface.work import Sent

ATTACHMENTS = "/raven/files"  # In the container of the agent: a folder for each chat, and in it one for each message.
OWN = 0  # In place of the id of a chat: the owner sent it to the bot. Telegram gives it to nobody.
STICKERS = 1 << 60  # The same for a sticker of a pack. No id at Telegram has more than 52 bits.
CHOSEN = (
    STICKERS + 1
)  # The same for a sticker that the conversation opens. In place of the message is its id, as a number.


class FileGiven(Sent):
    about: dict[str, str]  # What Telegram says about it, such as its kind and name. For Claude.
    # Only if the attachment itself can't be opened. Then the bytes are its small preview picture, or nothing.
    why: str = ""
    problem: str = ""  # The same as a sentence, for Claude.


class FileOpened(Sent):
    kind: str = ""  # What it is, by its content. Empty if Claude can see nothing of it.
    # Why it can't be opened. The agent has stored nothing then, and waits for the bot to give the reason, which can come with
    # the preview.
    why: str = ""
