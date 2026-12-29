"""The owner asks the conversation for stickers. Claude has the list of them all, can open their pictures, and shows the owner
any number of them, who then chooses one."""

import json
from pathlib import Path

from raven.agent.traces.traces import read
from raven.telegram.api import TelegramRejectedError
from raven_interface.attachments import CHOSEN
from raven_interface.trace import Step, Trace
from tests.raven.cards import asks, card
from tests.raven.fake_sdk import Uses
from tests.raven.harness import MIRA, OWEN, Harness
from tests.raven.sample_files import PNG
from tests.raven.stickers.test_descriptions import Json, gives, id_of, pack, says


def in_list(harness: Harness) -> list[Json]:
    """As Claude reads it."""
    path = harness.data / "history/stickers.jsonl"
    return [json.loads(line) for line in path.read_text().splitlines()] if path.exists() else []


def shows(*stickers: Json | str) -> Uses:
    ids = [each if isinstance(each, str) else id_of(each) for each in stickers]
    return Uses("show_stickers", lambda: {"ids": ids})


def seen(harness: Harness) -> list[str]:
    """The stickers that the owner sees now."""
    return [each.removeprefix("STICKER ") for each in harness.told if each.startswith("STICKER ")]


def cats(harness: Harness, *names: str) -> list[Json]:
    stickers = pack(harness, *names)
    gives(harness)
    return stickers


def test_the_list_says_what_is_on_each_one_and_where_it_is_from(harness: Harness) -> None:
    assert in_list(harness) == []
    says(harness, wave="a cat waves")
    wave, nap = cats(harness, "wave", "nap")
    harness.push("business_message", harness.message(OWEN, 1001, sticker={**wave, "set_name": "Cats"}))
    only = {**wave, "file_id": "x", "file_unique_id": "same-only", "emoji": "🐸"}
    harness.push("business_message", harness.message(MIRA, 1001, sticker=only))
    harness.settle()
    assert in_list(harness) == [
        {"id": id_of(wave), "emoji": "😂", "shows": "a cat waves", "packs": ["HUSH"], "used_in": [OWEN]},
        {"id": id_of(nap), "emoji": "😂", "packs": ["HUSH"]},
        {"id": id_of(only), "emoji": "🐸", "used_in": [MIRA]},
    ]
    harness.types("/stickers")
    harness.tap("HUSH")
    harness.tap("Remove")
    harness.tap("Remove")
    harness.settle()
    assert {each["id"] for each in in_list(harness)} == {id_of(wave), id_of(only)}


def test_claude_opens_the_pictures_that_it_asks_for(harness: Harness) -> None:
    wave, nap = cats(harness, "wave", "nap")
    harness.telegram.downloads.clear()
    ids = [id_of(nap), id_of(wave), "00000000", "../secret"]
    found = json.loads(asks(harness, Uses("get_stickers", lambda: {"ids": ids}), "ok"))
    assert [each["id"] for each in found] == ids
    assert [Path(each["path"]).read_bytes() for each in found[:2]] == [PNG + b"nap", PNG + b"wave"]
    assert all("problem" in each and "path" not in each for each in found[2:])
    assert harness.telegram.downloads == [nap["file_id"], wave["file_id"]] and harness.told[-1] == "ok"
    harness.types("/stickers")
    harness.tap("HUSH")
    harness.tap("Remove")
    harness.tap("Remove")
    harness.settle()
    assert not (harness.agent.folder / f"files/{CHOSEN}").exists()


def test_the_owner_gets_any_number_of_them_in_order_and_not_all_at_once(harness: Harness) -> None:
    stickers = cats(harness, *(f"s{number}" for number in range(12)))
    heard = asks(harness, shows(*stickers), "Which one?")
    assert "in this order" in heard and len(seen(harness)) < 5 and "Which one?" not in harness.told
    for _ in stickers:
        harness.wait(1)
    assert seen(harness) == [each["file_id"] for each in stickers] and harness.told[-1] == "Which one?"
    assert harness.telegram.to_people == []


def test_a_reply_to_one_says_which_it_is_and_it_gets_on_a_card(harness: Harness) -> None:
    says(harness, one="a cat", two="a dog")
    _, two = cats(harness, "one", "two")
    harness.writes(MIRA, "hi")
    asks(harness, shows(*harness.telegram.packs["Cats"]["stickers"]), "Which one?")
    for _ in range(3):
        harness.wait(1)
    [number] = [number for number, each in harness.telegram.bot_chat.items() if each["text"].endswith(two["file_id"])]
    harness.agent.sdk.will([card(harness, MIRA, sticker=id_of(two)), "Done."])
    harness.replies("this one for mira", to=number)
    assert f"[sticker 😂] {id_of(two)}" in harness.agent.sdk.prompts[-1]
    harness.tap("Send")
    assert harness.got() == [two["file_id"]]


def test_claude_hears_which_ids_are_none(harness: Harness) -> None:
    [cat] = cats(harness, "cat")
    heard = asks(harness, shows(cat, "00000000"), "ok")
    assert "Raven has no sticker with these ids: 00000000." in heard
    assert asks(harness, shows("nothing"), "ok") == "Raven has no sticker with these ids: nothing."


def test_none_is_lost_and_none_comes_twice_after_a_pause_and_a_restart(harness: Harness) -> None:
    stickers = cats(harness, "a", "b", "c")
    harness.telegram.fail["sendSticker"] = TelegramRejectedError(429)
    asks(harness, shows(*stickers), "ok")
    assert seen(harness) == []
    del harness.telegram.fail["sendSticker"]
    harness.start()
    for _ in range(5):
        harness.wait(1)
    assert seen(harness) == [each["file_id"] for each in stickers] and harness.told[-1] == "ok"


def test_clear_stops_those_that_have_not_come_yet(harness: Harness) -> None:
    asks(harness, shows(*cats(harness, *"abcdefgh")), "ok")
    harness.types("/clear")
    harness.wait(30)
    assert harness.told == ["Fresh start."]


def test_the_trace_of_a_look_at_stickers_names_no_chat() -> None:
    calls = [
        ("Read", {"file_path": "/chats/stickers.jsonl"}),
        ("mcp__raven__get_stickers", {"ids": ["x"]}),
        ("Read", {"file_path": f"/raven/files/{CHOSEN}/12/1.jpg"}),
    ]
    steps = [Step(id="x", name=name, began=0, ended=0, given=given) for name, given in calls]
    assert read(Trace.model_construct(steps=steps, is_whole=True)) == set()
