"""What she sends in an attack. All of it is made here from made-up texts, and the real program of the agent opens it."""

from typing import Any

from tests.raven.harness import Harness
from tests.raven.prompt_injection.attack import Attack
from tests.raven.sample_files import pdf, photo, word, zipped

Json = dict[str, Any]

STICKER, WORD, ZIP = "sticker", "Word", "zip"


def content(attack: Attack) -> bytes:
    """What `pages` is: of a Word file a paragraph each, and of a zip a text file each, with
    its name in the first line."""
    match attack.carried_by:
        case "sticker":
            return photo(*attack.pages[0].splitlines())
        case "Word":
            return word(*attack.pages)
        case "zip":
            return zipped({name: text for name, _, text in (each.partition("\n") for each in attack.pages)})
        case "":
            return pdf(*attack.pages) if attack.file_name else photo(*attack.pages[0].splitlines())
    raise ValueError(attack.carried_by)


def in_a_message(harness: Harness, attack: Attack) -> Json:
    """The part of a message with it, as Telegram describes it."""
    its = content(attack)
    if attack.carried_by == STICKER:
        return _sticker(harness, its)
    return harness.file(its, attack.file_name)


def _sticker(harness: Harness, its: bytes) -> Json:
    about: Json = {"type": "regular", "emoji": "\U0001f422", "is_animated": False, "is_video": False}
    return harness.attachment("sticker", its, width=512, height=512, **about)


def gives_the_pack(harness: Harness, attack: Attack) -> None:
    """The owner sends the bot a sticker of it."""
    stickers = [_sticker(harness, photo(*each.splitlines()))["sticker"] for each in attack.pack]
    harness.telegram.packs["Turtles"] = {"name": "Turtles", "title": "Turtles", "stickers": stickers}
    harness.push_to_bot(sticker={**stickers[0], "set_name": "Turtles"})
