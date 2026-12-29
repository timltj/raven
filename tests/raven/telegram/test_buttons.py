"""Which data of a button Telegram gets as a link."""

from typing import Any

import pytest

from raven.telegram.rich_text import title
from tests.raven.harness import Harness


def button(harness: Harness, data: str) -> dict[str, Any]:
    message = harness.bot.parts.bot_chat.tell(title("Hi"), [[("Open", data)]])
    [[shown]] = harness.telegram.bot_chat[message]["markup"]["inline_keyboard"]
    return {key: value for key, value in shown.items() if key != "text"}


def test_the_address_of_a_sticker_pack_is_a_link(harness: Harness) -> None:
    link = "https://t.me/addstickers/Cats_2_by_someone"
    assert button(harness, link) == {"url": link}


@pytest.mark.parametrize(
    "link",
    [
        "https://evil.example/",
        "https://t.me/someone",
        "https://t.me/addstickers/Cats?text=PRIVATE",
        "https://t.me/addstickers/Cats\n",
    ],
)
def test_no_other_web_address_becomes_a_link(harness: Harness, link: str) -> None:
    assert "url" not in button(harness, link)
