"""`/stickers`: the packs that the owner gave the bot, a page for each, and the way to remove one."""

import json
import re

import pytest

from raven.cards.cards import NO_STICKER
from raven.telegram.api import TelegramNotReached, TelegramRejected
from tests.raven.stickers.test_looks import gives, id_of, looks, pack, says, sizes
from tests.raven.stickers.test_news import named, news, sends
from tests.raven.stop import Stop
from tests.raven.world import MIRA, OWEN, World


def has(world: World, title: str, *stickers: str) -> str:
    """The owner gave the bot this pack."""
    gives(world, name := named(world, title, *stickers))
    return name


def removes(world: World, title: str) -> None:
    world.types("/stickers")
    world.tap(title)
    world.tap("Remove")
    world.tap("Remove")


def packs(world: World) -> list[str]:
    world.types("/stickers")
    page = world.telegram.bot_chat[max(world.telegram.bot_chat)]
    return [row[0]["text"] for row in page["markup"]["inline_keyboard"][:-1]]


def writes(world: World, person: int = MIRA) -> None:
    world.writes(person, "hi")
    world.settle()
    world.wait(5)


def test_the_list_has_the_titles_and_how_many_stickers_claude_has_looked_at(world: World) -> None:
    says(world, a="a cat")
    has(world, "Cats", "a", "b")
    says(world)  # The second and last try with the other one.
    says(world, c="a dog")
    has(world, "Dogs", "c")
    assert packs(world) == ["Dogs, 1 of 1", "Cats, 1 of 2"]  # The latest one first.
    assert "/stickers" not in world.telegram.typed.values()


def test_an_empty_page_says_how_to_add_one(world: World) -> None:
    world.types("/stickers")
    assert world.told[-1].startswith("No sticker packs yet\n") and "Send me a sticker" in world.told[-1]
    assert world.labels() == ["‹ Help"]


def test_a_pack_opens_in_telegram_and_leads_back_in_the_same_message(world: World) -> None:
    name = has(world, "Cats")
    world.types("/stickers")
    page, _ = world.button("Cats")
    count = len(world.told)
    world.tap("Cats")
    assert world.telegram.bot_chat[page]["text"] == "Cats\n\nI've looked at all of its 2 stickers."
    assert world.labels() == ["Open in Telegram", "Remove", "‹ All packs"]
    assert world.button("Open in Telegram")[1] == f"https://t.me/addstickers/{name}"
    world.tap("‹ All packs")
    assert world.labels() == ["Cats, 2 of 2", "‹ Help"] and len(world.told) == count


def test_the_page_of_a_pack_says_what_is_with_the_others(world: World) -> None:
    says(world)
    says(world, a="a cat")
    world.claude.hold()
    has(world, "Cats", "a", "b", "c")
    world.types("/stickers")
    world.tap("Cats")
    assert world.told[-1] == "Cats\n\nI've looked at 0 of its 3 stickers. I haven't got to the others yet."
    world.claude.release()
    world.settle()
    world.wait(5 * 60)  # The second and last try.
    world.types("/stickers")
    world.tap("Cats")
    assert "1 of its 3 stickers. I couldn't tell what is on the others" in world.told[-1]
    assert len(looks(world)) == 2


def test_many_packs_come_in_pages_and_the_way_back_leads_to_the_right_one(world: World) -> None:
    for number in range(10):
        has(world, f"Pack {number}", f"s{number}")
    assert len(packs(world)) == 9  # Eight of them, and the arrows.
    world.tap("Next")
    world.tap("Pack 0")
    world.tap("‹ All packs")
    assert "Pack 1, 1 of 1" in world.labels() and "Pack 9, 1 of 1" not in world.labels()


def test_the_longest_name_of_a_pack_fits_on_a_button(world: World) -> None:
    name = "x" * 64
    pack(world, "a", name=name)
    world.telegram.packs[name]["title"] = " \n"  # Then Telegram's name stands for it.
    gives(world, name)
    removes(world, "xxx")
    assert world.labels() == ["‹ Help"]


# --- to remove one ---


def test_remove_asks_once_and_cancel_keeps_the_pack(world: World) -> None:
    has(world, "Cats")
    world.types("/stickers")
    world.tap("Cats")
    world.tap("Remove")
    assert world.told[-1].startswith("Remove Cats?\n") and world.labels() == ["Remove", "‹ Cancel"]
    assert "If you've used one in a chat yourself, I may still suggest it there." in world.told[-1]
    [row, _] = world.telegram.bot_chat[max(world.telegram.bot_chat)]["markup"]["inline_keyboard"]
    assert row[0]["style"] == "danger"
    question, yes = world.button("Remove")
    world.tap("‹ Cancel")
    assert "Open in Telegram" in world.labels() and "A picture of Cats-1" in world.stored()
    world.tap("Remove")
    world.tap("Remove")
    assert world.told[-1].startswith("No sticker packs yet") and world.labels() == ["‹ Help"]
    assert "Cats" not in (world.data / "shared/stickers.json").read_text() and world.events("pack_removed")
    world.press(question, yes)  # A second tap on the same button.
    world.settle()
    assert "gone" in world.telegram.toasts[-1]


def test_only_what_no_other_pack_needs_is_deleted(world: World) -> None:
    has(world, "Cats", "both", "only")
    has(world, "Dogs", "both")
    removes(world, "Cats")
    assert "A picture of both" in world.stored() and "A picture of only" not in world.stored()
    assert packs(world) == ["Dogs, 1 of 1"] and len(looks(world)) == 1


def test_the_look_stops_and_the_answer_of_a_run_that_goes_on_is_dropped(world: World) -> None:
    world.claude.hold()
    has(world, "Cats", *(f"s{number}" for number in range(60)))
    assert len(looks(world)) == 1
    removes(world, "Cats")
    world.claude.release()
    for _ in range(4):
        world.wait(5 * 60)
    assert len(looks(world)) == 1 and "A picture of" not in world.stored()
    assert "described=0" in world.events("stickers_seen")[-1]


def test_another_pack_in_the_same_run_keeps_its_answer_and_waits_for_nothing(world: World) -> None:
    for title in ("Cats", "Dogs"):
        named(world, title, *(f"{title}-{number}" for number in range(30)))
        sends(world, f"{title}_by_someone")
    world.claude.hold()
    world.settle()
    assert sizes(world) == [50]
    removes(world, "Cats")
    world.claude.release()
    world.settle()
    assert (world.data / "shared/stickers.json").read_text().count(
        "A picture of Dogs"
    ) == 30 and "A picture of Cats" not in world.stored()


@pytest.mark.parametrize("by_id", [True, False])
def test_no_new_draft_has_a_sticker_of_a_removed_pack(world: World, by_id: bool) -> None:
    """Also if Claude still names one that it saw in the session before."""
    name = has(world, "Cats")
    cat = world.telegram.packs[name]["stickers"][0]
    world.claude.hold()
    writes(world)  # This run knows the pack, and it goes on while the owner removes it.
    removes(world, "Cats")
    world.claude.release()
    for _ in range(2):
        world.claude.will("ha", sticker=id_of(cat) if by_id else "😂")
        writes(world)
        assert "stickers" not in world.claude.requests[-1].data
        assert world.cards() == [f"Draft for Mira\n\n{NO_STICKER}\n\nha"]
        world.tap("Send")
    assert world.got() == ["ha", "ha"]


def test_a_draft_that_was_being_written_during_the_removal_has_none_either(world: World) -> None:
    has(world, "Cats")
    world.claude.will("ha", sticker="😂")
    world.claude.hold()
    writes(world)
    removes(world, "Cats")
    world.claude.release()
    world.settle()
    assert world.cards() == [f"Draft for Mira\n\n{NO_STICKER}\n\nha"]


def test_a_card_that_waits_keeps_its_sticker(world: World) -> None:
    name = has(world, "Cats")
    cat = world.telegram.packs[name]["stickers"][0]["file_id"]
    world.claude.will("ha", sticker="😂")
    writes(world)
    removes(world, "Cats")
    world.types("/inbox")
    world.tap("Mira")
    assert [world.told[-2], world.own_part()] == [f"STICKER {cat}", "Draft for Mira\n\nha\n\nThen the sticker above."]
    world.tap("Send")
    assert world.got() == ["ha", cat]


def test_a_sticker_that_the_owner_used_in_a_chat_stays_usable_there(world: World) -> None:
    name = has(world, "Cats")
    cat = world.telegram.packs[name]["stickers"][0]
    world.push("business_message", world.message(MIRA, 1001, sticker={**cat, "set_name": name}))
    removes(world, "Cats")
    for person, there in ((MIRA, True), (OWEN, False)):
        world.claude.will("ha", sticker="😂")
        writes(world, person)
        assert (f"STICKER {cat['file_id']}" in world.told) is there
        world.tap("Send")
    assert world.got() == ["ha", cat["file_id"]] and world.got(OWEN) == ["ha"]


def test_a_removed_pack_can_come_back_and_is_looked_at_again(world: World) -> None:
    has(world, "Cats")
    removes(world, "Cats")
    has(world, "Cats")
    assert packs(world) == ["Cats, 2 of 2"] and len(looks(world)) == 2


def test_the_message_about_new_packs_leaves_out_a_removed_one(world: World) -> None:
    has(world, "Cats")
    has(world, "Dogs")
    removes(world, "Cats")
    assert "Cats" not in news(world)[0] and "Dogs" in news(world)[0]
    world.telegram.owner_deletes(next(at for at, its in world.telegram.bot_chat.items() if its["text"] in news(world)))
    removes(world, "Dogs")
    assert news(world) == []  # Nothing comes back only to say that a pack is gone.


# --- packs from before they had a title ---


def from_before(world: World, *names: str) -> None:
    old = {
        "packs": {name: [{"id": f"id-{name}", "file": f"same-{name}", "emoji": "😂"}] for name in names},
        "shows": {f"same-{name}": "a cat" for name in names},
    }
    (world.data / "shared/stickers.json").write_text(json.dumps(old))


def test_a_pack_from_before_gets_its_title_without_a_look(world: World) -> None:
    from_before(world, named(world, "Cats"), named(world, "Dogs"))
    world.start()
    world.settle()
    assert packs(world) == ["Dogs, 1 of 1", "Cats, 1 of 1"] and looks(world) == []
    world.start()
    world.settle()
    assert [method for method, _ in world.telegram.calls].count("getStickerSet") == 2 and news(world) == []


def test_without_an_answer_it_has_telegrams_name_and_there_is_another_try(world: World) -> None:
    from_before(world, named(world, "Cats"), "Gone_pack")
    world.telegram.fail["getStickerSet"] = TelegramNotReached("x")
    world.start()
    world.draft("yo")  # Everything else works.
    assert world.cards() and packs(world) == ["Gone_pack, 1 of 1", "Cats_by_someone, 1 of 1"]
    world.telegram.fail["getStickerSet"] = TelegramRejected(429)
    world.wait(5 * 60)
    del world.telegram.fail["getStickerSet"]
    world.wait(5 * 60)
    assert packs(world) == ["Gone_pack, 1 of 1", "Cats, 1 of 1"]
    asked = [method for method, _ in world.telegram.calls].count("getStickerSet")
    world.wait(5 * 60)
    assert [method for method, _ in world.telegram.calls].count("getStickerSet") == asked  # Not for ever.


def test_a_stop_at_any_write_of_a_removal_keeps_the_other_pack(world: World, stop: Stop) -> None:
    has(world, "Dogs")
    for nth in range(1, 6):
        for after in (False, True):
            has(world, "Cats")
            world.types("/stickers")
            world.tap("Cats")
            world.tap("Remove")
            stop.at_write(nth, after)
            world.tap("Remove")
            stop.restart()
            left = [re.split(",", each)[0] for each in packs(world)]
            assert left in (["Dogs"], ["Cats", "Dogs"])
            shows = (world.data / "shared/stickers.json").read_text()
            assert "A picture of Dogs-1" in shows and ("A picture of Cats-1" in shows) == ("Cats" in left)
    assert stop.happened
