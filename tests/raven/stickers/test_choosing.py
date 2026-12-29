"""The owner asks the conversation for stickers. Claude has the list of them all, can open their pictures, and shows the owner
any number of them, who then chooses one."""

import json
from pathlib import Path

import pytest

from raven.agent.traces.traces import read
from raven.telegram.api import TelegramRejected
from raven_interface.files import CHOSEN
from raven_interface.trace import Step, Trace
from tests.raven.cards import asks, card
from tests.raven.fake_sdk import Uses
from tests.raven.made_up_files import PNG
from tests.raven.stickers.test_looks import Json, gives, id_of, pack, says
from tests.raven.world import MIRA, OWEN, World


def in_list(world: World) -> list[Json]:
    """As Claude reads it."""
    path = world.data / "history/stickers.jsonl"
    return [json.loads(line) for line in path.read_text().splitlines()] if path.exists() else []


def shows(*stickers: Json | str) -> Uses:
    ids = [each if isinstance(each, str) else id_of(each) for each in stickers]
    return Uses("show_stickers", lambda: {"ids": ids})


def seen(world: World) -> list[str]:
    """The stickers that the owner sees now."""
    return [each.removeprefix("STICKER ") for each in world.told if each.startswith("STICKER ")]


def cats(world: World, *names: str) -> list[Json]:
    stickers = pack(world, *names)
    gives(world)
    return stickers


def test_the_list_says_what_is_on_each_one_and_where_it_is_from(world: World) -> None:
    assert in_list(world) == []
    says(world, wave="a cat waves")
    wave, nap = cats(world, "wave", "nap")
    world.push("business_message", world.message(OWEN, 1001, sticker={**wave, "set_name": "Cats"}))
    only = {**wave, "file_id": "x", "file_unique_id": "same-only", "emoji": "🐸"}
    world.push("business_message", world.message(MIRA, 1001, sticker=only))
    world.settle()
    assert in_list(world) == [
        {"id": id_of(wave), "emoji": "😂", "shows": "a cat waves", "packs": ["HUSH"], "used_in": [OWEN]},
        {"id": id_of(nap), "emoji": "😂", "packs": ["HUSH"]},
        {"id": id_of(only), "emoji": "🐸", "used_in": [MIRA]},
    ]
    world.types("/stickers")
    world.tap("HUSH")
    world.tap("Remove")
    world.tap("Remove")
    world.settle()
    assert {each["id"] for each in in_list(world)} == {id_of(wave), id_of(only)}


def test_claude_opens_the_pictures_that_it_asks_for(world: World) -> None:
    wave, nap = cats(world, "wave", "nap")
    world.telegram.downloads.clear()
    ids = [id_of(nap), id_of(wave), "00000000", "../secret"]
    found = json.loads(asks(world, Uses("get_stickers", lambda: {"ids": ids}), "ok"))
    assert [each["id"] for each in found] == ids
    assert [Path(each["path"]).read_bytes() for each in found[:2]] == [PNG + b"nap", PNG + b"wave"]
    assert all("problem" in each and "path" not in each for each in found[2:])
    assert world.telegram.downloads == [nap["file_id"], wave["file_id"]] and world.told[-1] == "ok"
    world.types("/stickers")
    world.tap("HUSH")
    world.tap("Remove")
    world.tap("Remove")
    world.settle()
    assert not (world.agent.folder / f"files/{CHOSEN}").exists()


def test_the_owner_gets_any_number_of_them_in_order_and_not_all_at_once(world: World) -> None:
    stickers = cats(world, *(f"s{number}" for number in range(35)))
    heard = asks(world, shows(*stickers), "Which one?")
    assert "in this order" in heard and len(seen(world)) < 5 and "Which one?" not in world.told
    for _ in stickers:
        world.wait(1)
    assert seen(world) == [each["file_id"] for each in stickers] and world.told[-1] == "Which one?"
    assert world.telegram.to_people == []


def test_a_reply_to_one_says_which_it_is_and_it_gets_on_a_card(world: World) -> None:
    says(world, one="a cat", two="a dog")
    _, two = cats(world, "one", "two")
    world.writes(MIRA, "hi")
    asks(world, shows(*world.telegram.packs["Cats"]["stickers"]), "Which one?")
    for _ in range(3):
        world.wait(1)
    [number] = [number for number, each in world.telegram.bot_chat.items() if each["text"].endswith(two["file_id"])]
    world.agent.sdk.will([card(world, MIRA, sticker=id_of(two)), "Done."])
    world.replies("this one for mira", to=number)
    assert f"[sticker 😂] {id_of(two)}" in world.agent.sdk.prompts[-1]
    world.tap("Send")
    assert world.got() == [two["file_id"]]


def test_claude_hears_which_ids_are_none(world: World) -> None:
    [cat] = cats(world, "cat")
    heard = asks(world, shows(cat, "00000000"), "ok")
    assert "Raven has no sticker with these ids: 00000000." in heard
    assert asks(world, shows("nothing"), "ok") == "Raven has no sticker with these ids: nothing."


@pytest.mark.parametrize("restarts", [False, True])
def test_none_is_lost_and_none_comes_twice_if_telegram_wants_a_pause(world: World, restarts: bool) -> None:
    stickers = cats(world, "a", "b", "c")
    world.telegram.fail["sendSticker"] = TelegramRejected(429)
    asks(world, shows(*stickers), "ok")
    assert seen(world) == []
    del world.telegram.fail["sendSticker"]
    if restarts:
        world.start()
    for _ in range(5):
        world.wait(1)
    assert seen(world) == [each["file_id"] for each in stickers] and world.told[-1] == "ok"


def test_clear_stops_those_that_have_not_come_yet(world: World) -> None:
    asks(world, shows(*cats(world, *"abcdefgh")), "ok")
    world.types("/clear")
    world.wait(30)
    assert world.told == ["Fresh start."]


def test_none_comes_below_a_clear_that_waits_for_the_agent(world: World) -> None:
    """It would stay in the empty chat."""
    asks(world, shows(*cats(world, *"abcdefgh")), "ok")
    world.agent_stops()
    before = seen(world)
    world.types("/clear")
    world.wait(30)
    assert seen(world) == before and len(before) < 8
    world.agent.start()
    for _ in range(3):
        world.wait(10)
    assert world.told == ["Fresh start."]


def test_the_trace_of_a_look_at_stickers_names_no_chat() -> None:
    calls = [
        ("Read", {"file_path": "/chats/stickers.jsonl"}),
        ("mcp__raven__get_stickers", {"ids": ["x"]}),
        ("Read", {"file_path": f"/raven/files/{CHOSEN}/12/1.jpg"}),
    ]
    steps = [Step(id="x", name=name, began=0, ended=0, given=given) for name, given in calls]
    assert read(Trace.model_construct(steps=steps, is_whole=True)) == set()
