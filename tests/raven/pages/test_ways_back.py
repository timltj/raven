"""A walk through every page of the bot. It starts from each command in Telegram's menu and taps every button, so a new page
is in it by itself, as long as a command or a button leads there."""

import re
from typing import Any

import pytest

from raven.core.events import Button
from tests.raven.harness import Harness
from tests.raven.pages.test_help import TOPICS
from tests.raven.stickers.test_stickers import gives, pack, sticker

Path = tuple[str, ...]  # A command, and then the labels of the buttons to tap.
Shown = tuple[
    str, ...
]  # A page as the owner sees it: its text and its labels. Two pages of a list differ only in these.
MOST_LEVELS = 5


def commands(harness: Harness) -> list[str]:
    """What the menu has, and `/start`, which Telegram offers by itself. `/clear` opens no page."""
    menus = [params["commands"] for method, params in harness.telegram.calls if method == "setMyCommands"]
    return ["/start", *(f"/{each['command']}" for each in menus[-1] if each["command"] != "clear")]


def rows(harness: Harness, page: int) -> list[list[dict[str, Any]]]:
    found: list[list[dict[str, Any]]] = harness.telegram.bot_chat[page]["markup"].get("inline_keyboard", [])
    return found


def shown(harness: Harness, page: int) -> Shown:
    its = harness.telegram.bot_chat[page]["text"], *(each["text"] for row in rows(harness, page) for each in row)
    return tuple(re.sub("(Person|Pack)[A-Z]", "NAME", each) for each in its)  # The pages of two people are alike.


def steps(harness: Harness) -> None:
    """Enough for a page, because there are many: the memory comes from the agent, and is there in the next step."""
    harness.bot.step()
    harness.bot.step()


def tap(harness: Harness, page: int, label: str) -> None:
    [data] = {each["callback_data"] for row in rows(harness, page) for each in row if each["text"] == label}
    harness.press(page, data)
    steps(harness)


def follow(harness: Harness, path: Path) -> int:
    """Open a page. Returns its message, which stays the same with each tap."""
    command, *labels = path
    harness.tell_bot(command)
    steps(harness)
    page = max(harness.telegram.bot_chat)
    for label in labels:
        tap(harness, page, label)
    return page


def walk(harness: Harness, starts: list[str]) -> dict[Shown, Path]:
    """Each page, and the way to it. A red button acts and leads to no page, and so does one that changes a setting, so nobody
    taps these."""
    found: dict[Shown, Path] = {}
    waiting: list[Path] = [(start,) for start in starts]
    while waiting:
        path = waiting.pop(0)
        page = follow(harness, path)
        if (its := shown(harness, page)) not in found:
            found[its] = path
            waiting += [
                (*path, each["text"])
                for row in rows(harness, page)
                for each in row
                if "callback_data" in each
                and each.get("style") != "danger"
                and not each["callback_data"].startswith(f"{Button.CHOOSE}:")
            ]
    return found


def fill(harness: Harness) -> None:
    """More people than one page has room for, and a memory that needs two pages. `stickers/test_page.py` has many packs."""
    for person in range(3001, 3010):
        harness.profiles[person] = (f"Person{chr(person - 3001 + ord('A'))}", "Madeup")
        harness.draft("yo", person=person)
        memory = harness.agent.folder / f"work/memory/person{person}-{person}.md"
        memory.write_text("Has a cat\n" * (500 if person == 3001 else 1))
    pack(harness, sticker("cat"), sticker("dog", "👍"), name="A")
    harness.telegram.packs["A"]["title"] = "PackA"
    gives(harness, sticker("cat", set_name="A"))


@pytest.mark.parametrize("state", ["full", "disconnected"])
def test_every_page_has_a_way_back_that_ends_at_the_help(harness: Harness, state: str) -> None:
    if state == "full":
        fill(harness)
    else:
        harness.connect(enabled=False)
        harness.settle()
    front = shown(harness, follow(harness, ("/help",)))
    pages = walk(harness, commands(harness))
    titles = {text.split("\n")[0] for text, *_ in pages}
    assert titles >= {*TOPICS, "Details"}
    if state == "full":  # Else the walk missed what a list leads to.
        assert titles >= {"Who's waiting", "Memory", "NAME", "My skills"}
        assert titles >= {"Sticker packs", "Remove NAME?"}
    for path in pages.values():
        page = follow(harness, path)
        for _ in range(MOST_LEVELS):
            if shown(harness, page) == front:
                break
            last = rows(harness, page)[-1:]
            assert last and len(last[0]) == 1 and last[0][0]["text"].startswith(("‹ ", "Help")), path
            tap(harness, page, last[0][0]["text"])
        assert shown(harness, page) == front, path


def test_the_help_leads_to_the_page_of_each_command(harness: Harness) -> None:
    """So nobody has to know a command. One that is in the menu but not in the help fails here."""
    pages = walk(harness, ["/help"])
    for command in commands(harness)[1:]:
        assert shown(harness, follow(harness, (command,))) in pages, command
