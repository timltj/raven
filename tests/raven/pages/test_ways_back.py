"""A walk through every page of the bot. It starts from each command in Telegram's menu and taps every button, so a new page
is in it by itself, as long as a command or a button leads there."""

import re
from typing import Any

import pytest

from raven.core.events import Button
from tests.raven.pages.test_help import TOPICS
from tests.raven.stickers.test_stickers import gives, pack, sticker
from tests.raven.world import World

Path = tuple[str, ...]  # A command, and then the labels of the buttons to tap.
Shown = tuple[
    str, ...
]  # A page as the owner sees it: its text and its labels. Two pages of a list differ only in these.
MOST_LEVELS = 5


def commands(world: World) -> list[str]:
    """What the menu has, and `/start`, which Telegram offers by itself. `/clear` opens no page."""
    menus = [params["commands"] for method, params in world.telegram.calls if method == "setMyCommands"]
    return ["/start", *(f"/{each['command']}" for each in menus[-1] if each["command"] != "clear")]


def rows(world: World, page: int) -> list[list[dict[str, Any]]]:
    found: list[list[dict[str, Any]]] = world.telegram.bot_chat[page]["markup"].get("inline_keyboard", [])
    return found


def shown(world: World, page: int) -> Shown:
    its = world.telegram.bot_chat[page]["text"], *(each["text"] for row in rows(world, page) for each in row)
    return tuple(re.sub("(Person|Pack)[A-Z]", "NAME", each) for each in its)  # The pages of two people are alike.


def steps(world: World) -> None:
    """Enough for a page, because there are many: the memory comes from the agent, and is there in the next step."""
    world.bot.step()
    world.bot.step()


def tap(world: World, page: int, label: str) -> None:
    [data] = {each["callback_data"] for row in rows(world, page) for each in row if each["text"] == label}
    world.press(page, data)
    steps(world)


def follow(world: World, path: Path) -> int:
    """Open a page. Returns its message, which stays the same with each tap."""
    command, *labels = path
    world.tell_bot(command)
    steps(world)
    page = max(world.telegram.bot_chat)
    for label in labels:
        tap(world, page, label)
    return page


def walk(world: World, starts: list[str]) -> dict[Shown, Path]:
    """Each page, and the way to it. A red button acts and leads to no page, and so does one that changes a setting, so nobody
    taps these."""
    found: dict[Shown, Path] = {}
    waiting: list[Path] = [(start,) for start in starts]
    while waiting:
        path = waiting.pop(0)
        page = follow(world, path)
        if (its := shown(world, page)) not in found:
            found[its] = path
            waiting += [
                (*path, each["text"])
                for row in rows(world, page)
                for each in row
                if "callback_data" in each
                and each.get("style") != "danger"
                and not each["callback_data"].startswith(f"{Button.CHOOSE}:")
            ]
    return found


def fill(world: World) -> None:
    """More of everything than one page has room for."""
    for person in range(3001, 3010):
        world.profiles[person] = (f"Person{chr(person - 3001 + ord('A'))}", "Madeup")
        world.draft("yo", person=person)
        memory = world.agent.folder / f"work/memory/person{person}-{person}.md"
        memory.write_text("Has a cat\n" * (900 if person == 3001 else 1))
    for letter in "ABCDEFGHI":
        pack(world, sticker(f"cat-{letter}"), sticker(f"dog-{letter}", "👍"), name=letter)
        world.telegram.packs[letter]["title"] = f"Pack{letter}"
        gives(world, sticker(f"cat-{letter}", set_name=letter))


@pytest.mark.parametrize("state", ["full", "empty", "no right", "disconnected"])
def test_every_page_has_a_way_back_that_ends_at_the_help(world: World, state: str) -> None:
    if state == "full":
        fill(world)
    elif state != "empty":
        world.connect(enabled=state == "no right")
        world.settle()
    front = shown(world, follow(world, ("/help",)))
    pages = walk(world, commands(world))
    titles = {text.split("\n")[0] for text, *_ in pages}
    assert titles >= {*TOPICS, "Details"}
    if state == "full":  # Else the walk missed what a list leads to.
        assert titles >= {"Who's waiting", "Memory", "NAME", "My skills"}
        assert titles >= {"Sticker packs", "Remove NAME?"}
    for path in pages.values():
        page = follow(world, path)
        for _ in range(MOST_LEVELS):
            if shown(world, page) == front:
                break
            last = rows(world, page)[-1:]
            assert last and len(last[0]) == 1 and last[0][0]["text"].startswith(("‹ ", "Help")), path
            tap(world, page, last[0][0]["text"])
        assert shown(world, page) == front, path


def test_the_help_leads_to_the_page_of_each_command(world: World) -> None:
    """So nobody has to know a command. One that is in the menu but not in the help fails here."""
    pages = walk(world, ["/help"])
    for command in commands(world)[1:]:
        assert shown(world, follow(world, (command,))) in pages, command
