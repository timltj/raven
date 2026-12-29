"""If a text is an emoji, and what makes two of them the same one."""

import re

AS_PICTURE = "\ufe0f"  # A sign behind some emojis that changes only how they look.
PLAIN = re.compile("[A-Za-z0-9]")


def is_emoji(text: str) -> bool:
    """False for the id of a sticker and for words. An emoji such as the one for "1" has one plain sign."""
    return len(PLAIN.findall(text)) < 2


def plain(emoji: str) -> str:
    """Two that differ only in how they look are the same then."""
    return emoji.strip().replace(AS_PICTURE, "")
