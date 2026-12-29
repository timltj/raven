"""The list of commands behind Telegram's menu button. An older app can have left another one there."""

from raven.telegram.api import TelegramNotReachedError
from tests.raven.fake_telegram import OWNER
from tests.raven.harness import Harness


def menus(harness: Harness) -> list[object]:
    return [params for method, params in harness.telegram.calls if method == "setMyCommands"]


def test_the_owner_sees_the_commands_that_work_and_a_stranger_sees_none(harness: Harness) -> None:
    [menu] = menus(harness)
    assert isinstance(menu, dict)
    names = [each["command"] for each in menu["commands"]]
    assert names == ["inbox", "memory", "stickers", "status", "help", "settings", "clear"] and menu["scope"] == {
        "type": "chat",
        "chat_id": OWNER,
    }
    assert {"type": "default"} in [params.get("scope") for _, params in harness.telegram.calls]
    pages = []
    for name in names:
        harness.types(f"/{name}")
        pages.append(harness.told[-1].split("\n")[0])
    assert pages == [
        "Nobody's waiting",
        "Memory",
        "No sticker packs yet",
        "All good",
        "Hi, I'm Raven",
        "Settings",
        "Fresh start.",
    ]
    assert len(menus(harness)) == 1  # Once after each start.


def test_nobody_has_a_menu_before_the_bot_knows_its_owner(new: Harness) -> None:
    new.settle()
    assert menus(new) == []


def test_without_a_menu_everything_else_works_and_it_comes_later(harness: Harness) -> None:
    harness.telegram.fail["setChatMenuButton"] = TelegramNotReachedError("x")
    harness.start()
    harness.draft("yo")
    assert harness.cards() and len(harness.events("menu_not_set")) == 1
    del harness.telegram.fail["setChatMenuButton"]
    before = len(menus(harness))
    harness.wait(5 * 60)
    harness.wait(5 * 60)
    assert len(menus(harness)) == before + 1
