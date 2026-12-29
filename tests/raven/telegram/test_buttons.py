"""Which data of a button Telegram gets as a link."""

from typing import Any

import pytest

from raven.telegram.styled import title
from tests.raven.world import World


def button(world: World, data: str) -> dict[str, Any]:
    message = world.bot.parts.bot_chat.tell(title("Hi"), [[("Open", data)]])
    [[shown]] = world.telegram.bot_chat[message]["markup"]["inline_keyboard"]
    return {key: value for key, value in shown.items() if key != "text"}


def test_the_address_of_a_sticker_pack_is_a_link(world: World) -> None:
    link = "https://t.me/addstickers/Cats_2_by_someone"
    assert button(world, link) == {"url": link}


@pytest.mark.parametrize(
    "link",
    [
        "https://evil.example/",
        "https://t.me/someone",
        "http://t.me/addstickers/Cats",
        "https://t.me.evil.example/addstickers/Cats",
        "https://t.me/addstickers/",
        "https://t.me/addstickers/Cats/more",
        "https://t.me/addstickers/Cats?text=PRIVATE",
        "https://t.me/addstickers/Cats#PRIVATE",
        "https://t.me/addstickers/Cats\n",
        "https://t.me/addstickers/Cäts",
        "see https://t.me/addstickers/Cats",
    ],
)
def test_no_other_web_address_becomes_a_link(world: World, link: str) -> None:
    assert "url" not in button(world, link)
