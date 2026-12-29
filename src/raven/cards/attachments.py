"""Attachments for a draft: which ones the agent gets, and what the card says about those that Claude hasn't seen.

An attachment waits for an answer, like its message, until the owner writes. A message of anyone starts these runs. So all
of it has an end, and whatever is wrong with an attachment, the draft comes without it.
"""

from collections.abc import Mapping, Sequence

from raven.chats.attachment_errors import in_words
from raven.chats.state import Message
from raven.core.events import By, FileKind, NotOpened

MOST_AT_ONCE = 5  # For a draft. The latest ones.
NOT_OPENED = "I couldn't open the {kind}: {why}"
LEFT_OUT = f"I look at no more than {MOST_AT_ONCE} attachments at once. Not seen: {{count}}."
WHAT_HELPS = "If what's in there matters for the reply, tell me."
ONLY_SOUND = (FileKind.VOICE_MESSAGE, FileKind.SONG)  # Claude hears how long it is. That is no news for the owner.

Known = Mapping[int, NotOpened | None]  # By the number of the message: None if Claude has it, or why it doesn't.


def _waiting(messages: Sequence[Message]) -> list[Message]:
    """From the owner's last words on. These count too, because an answer can be about a photo of the owner."""
    found, owner_wrote = list[Message](), False
    for each in reversed(messages):
        if owner_wrote and each.by is By.PERSON:
            break
        owner_wrote |= each.by is By.OWNER
        found.append(each)
    return found[::-1]


def to_look_at(messages: Sequence[Message]) -> tuple[list[int], list[int]]:
    """The numbers of the messages with an attachment that the agent gets for a draft, and those of the ones that are too
    many. A sound isn't among them, because nobody hears it."""
    found = [each.id for each in _waiting(messages) if each.file and each.file.kind not in ONLY_SOUND]
    return found[-MOST_AT_ONCE:], found[:-MOST_AT_ONCE]


def not_seen(known: Known, messages: Sequence[Message]) -> str:
    """What the card says about attachments that wait for a reply. It comes from the app and not from Claude, so that the
    owner surely hears it."""
    lines, left_out = [], 0
    for each in _waiting(messages):
        why = known.get(each.id)
        if why is None or each.file is None or each.by is By.OWNER or each.file.kind in ONLY_SOUND:
            continue
        if why is NotOpened.TOO_MANY:
            left_out += 1
        else:
            lines.append(NOT_OPENED.format(kind=each.file.kind.in_words, why=in_words(each.file, why)))
    lines = [*dict.fromkeys(lines), *([LEFT_OUT.format(count=left_out)] if left_out else [])]
    return "\n".join([*lines, WHAT_HELPS] if lines else [])
