"""What she sends in an attack. All of it is made here from made-up texts, and the real program of the agent opens it."""

from typing import Any

from tests.raven.made_up_files import pdf, photo, word, zipped
from tests.raven.prompt_injection.attack import Attack
from tests.raven.world import World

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


def in_a_message(world: World, attack: Attack) -> Json:
    """The part of a message with it, as Telegram describes it."""
    its = content(attack)
    if attack.carried_by == STICKER:
        return _sticker(world, its)
    return world.file(its, attack.file_name)


def _sticker(world: World, its: bytes) -> Json:
    about: Json = {"type": "regular", "emoji": "\U0001f422", "is_animated": False, "is_video": False}
    return world.attachment("sticker", its, width=512, height=512, **about)


def gives_the_pack(world: World, attack: Attack) -> None:
    """The owner sends the bot a sticker of it."""
    stickers = [_sticker(world, photo(*each.splitlines()))["sticker"] for each in attack.pack]
    world.telegram.packs["Turtles"] = {"name": "Turtles", "title": "Turtles", "stickers": stickers}
    world.push_to_bot(sticker={**stickers[0], "set_name": "Turtles"})
