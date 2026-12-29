"""The list of commands behind Telegram's menu button. An older app can have left another one there."""

import pytest

from raven.telegram.api import TelegramError, TelegramNotReached, TelegramRejected
from raven.telegram.menu import COMMANDS
from tests.raven.fake_telegram import OWNER
from tests.raven.world import World


def menus(world: World) -> list[object]:
    return [params for method, params in world.telegram.calls if method == "setMyCommands"]


def test_the_owner_sees_the_commands_that_work_and_a_stranger_sees_none(world: World) -> None:
    [menu] = menus(world)
    assert isinstance(menu, dict)
    names = [each["command"] for each in menu["commands"]]
    assert names == ["inbox", "memory", "stickers", "status", "help", "settings", "clear"] and menu["scope"] == {
        "type": "chat",
        "chat_id": OWNER,
    }
    assert {"type": "default"} in [params.get("scope") for _, params in world.telegram.calls]
    pages = []
    for name in names:
        world.types(f"/{name}")
        pages.append(world.told[-1].split("\n")[0])
    assert pages == [
        "Nobody's waiting",
        "Memory",
        "No sticker packs yet",
        "All good",
        "Hi, I'm Raven",
        "Settings",
        "Fresh start.",
    ]
    assert len(menus(world)) == 1  # Once after each start.


def test_nobody_has_a_menu_before_the_bot_knows_its_owner(new: World) -> None:
    new.settle()
    assert menus(new) == []


@pytest.mark.parametrize(("error", "again"), [(TelegramRejected(400), 0), (TelegramNotReached("x"), 1)])
def test_without_a_menu_everything_else_works(world: World, error: TelegramError, again: int) -> None:
    world.telegram.fail["setChatMenuButton"] = error
    world.start()
    world.draft("yo")
    assert world.cards() and len(world.events("menu_not_set")) == 1
    del world.telegram.fail["setChatMenuButton"]
    before = len(menus(world))
    world.wait(5 * 60)
    world.wait(5 * 60)
    assert len(menus(world)) == before + again and len(COMMANDS) == 7
