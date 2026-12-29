"""Which stickers a draft can have: the ones that the owner uses in that chat, and the packs that they gave the bot."""

from typing import Any

import pytest

from raven.cards.cards import NO_STICKER
from raven.telegram.api import TelegramRejected, TelegramUnknown
from tests.raven.fake_telegram import Goes
from tests.raven.made_up_files import PNG
from tests.raven.stop import Stop
from tests.raven.world import MIRA, OWEN, World


def sticker(name: str, emoji: str = "😂", kind: str = "regular", **extra: Any) -> dict[str, Any]:
    return {"file_id": f"id-{name}", "file_unique_id": f"file-{name}", "type": kind, "emoji": emoji, **extra}


def pack(world: World, *stickers: dict[str, Any], name: str = "Cats") -> None:
    world.telegram.packs[name] = {"name": name, "title": "HUSH", "stickers": list(stickers)}


def gives(world: World, one: dict[str, Any]) -> None:
    """The owner sends the bot a sticker."""
    world.push("message", {**world.message(1001, 1001), "sticker": one})
    world.settle()


def test_the_owner_sees_the_sticker_and_then_it_goes_out_last(world: World) -> None:
    pack(world, sticker("cat"), sticker("dog", "👍"))
    gives(world, sticker("cat", set_name="Cats"))
    assert "2 stickers" in world.told[-1] and world.events("pack_added")
    world.claude.will("nooo", sticker="👍")
    world.writes(MIRA, "i fell")
    world.settle()
    world.wait(5)
    assert world.claude.requests[-1].data["sticker_emojis"] == {"owner_uses_here": [], "others": ["😂", "👍"]}
    assert [world.told[-2], world.own_part()] == ["STICKER id-dog", "Draft for Mira\n\nnooo\n\nThen the sticker above."]
    assert [sound for sound in world.telegram.sounds if sound == "STICKER"] == []
    world.tap("Send")
    assert world.got() == ["nooo", "id-dog"] and "STICKER id-dog" not in world.told
    world.draft("ok", text="haha")
    assert ("owner, not their words", "[sticker 👍]") in world.asked()


def test_a_sticker_that_they_use_is_known_in_that_chat_only(world: World) -> None:
    world.push("business_message", world.message(MIRA, 1001, sticker=sticker("inside-joke", "🐸")))
    world.push("business_message", world.message(OWEN, OWEN, sticker=sticker("of-owen", "🐙")))
    world.telegram.files["id-of-owen"] = PNG
    world.settle()
    world.wait(5)
    assert world.claude.requests[-1].data["person"] == "Owen" and "sticker_emojis" not in world.claude.requests[-1].data
    world.claude.will(sticker="🐸")
    world.writes(OWEN, "hi")
    world.settle()
    world.wait(5)
    assert world.cards("Owen") == ["Draft for Owen\n\n🐸"]  # Not the sticker of the other chat, so only the emoji.
    world.claude.will(sticker="🐸")
    world.writes(MIRA, "hi")
    world.settle()
    world.wait(5)
    assert world.claude.requests[-1].data["sticker_emojis"] == {"owner_uses_here": ["🐸"], "others": []}
    assert world.cards() == ["Draft for Mira\n\nThe sticker above."]
    assert world.labels()[-3:] == ["Send", "Say what to change", "Dismiss"]  # There is no text to copy.
    world.tap("Send")
    assert world.got() == ["id-inside-joke"]


def test_their_latest_sticker_for_an_emoji_comes_before_the_pack(world: World) -> None:
    pack(world, sticker("pack"))
    gives(world, sticker("pack", set_name="Cats"))
    for name in ("old", "new"):
        world.push("business_message", world.message(MIRA, 1001, sticker=sticker(name)))
    world.claude.will("ha", sticker="😂")
    world.writes(MIRA, "hi")
    world.settle()
    world.wait(5)
    assert "STICKER id-new" in world.told


def test_what_they_forward_or_what_the_app_sent_is_not_their_choice(world: World) -> None:
    world.push("business_message", world.message(MIRA, 1001, sticker=sticker("a"), forward_origin={}))
    world.push("business_message", world.message(MIRA, 1001, sticker=sticker("b"), sender_business_bot={}))
    world.draft("yo")
    assert "sticker_emojis" not in world.claude.requests[-1].data


@pytest.mark.parametrize("chosen", ["12345678", "🐙"])
def test_the_card_says_it_if_the_sticker_that_claude_named_is_not_there(world: World, chosen: str) -> None:
    pack(world, sticker("cat"))
    gives(world, sticker("cat", set_name="Cats"))
    world.claude.will("ha", sticker=chosen)
    world.writes(MIRA, "hi")
    world.settle()
    world.wait(5)
    assert world.cards() == [f"Draft for Mira\n\n{NO_STICKER}\n\nha"]
    world.tap("Send")
    assert world.got() == ["ha"]


def test_a_heart_is_found_however_it_is_written(world: World) -> None:
    world.push("business_message", world.message(MIRA, 1001, sticker=sticker("heart", "❤️")))
    world.claude.will("aw", sticker="❤")
    world.writes(MIRA, "hi")
    world.settle()
    world.wait(5)
    assert "STICKER id-heart" in world.told


def test_a_pack_that_telegram_does_not_give_or_that_has_no_name(world: World) -> None:
    gives(world, sticker("x", set_name="Gone"))
    assert "doesn't have this pack" in world.told[-1]
    gives(world, sticker("x"))
    assert "isn't in a pack" in world.told[-1]
    pack(world, sticker("x", kind="custom_emoji"), sticker("y", premium_animation={}), name="Emoji")
    gives(world, sticker("x", set_name="Emoji"))
    assert "no sticker in it" in world.told[-1]
    world.telegram.fail["getStickerSet"] = TelegramUnknown("x")
    gives(world, sticker("x", set_name="Cats"))
    assert "didn't answer" in world.told[-1]
    world.draft("yo")
    assert "sticker_emojis" not in world.claude.requests[-1].data


def test_a_sticker_that_the_owner_cannot_see_is_not_sent(world: World) -> None:
    world.push("business_message", world.message(MIRA, 1001, sticker=sticker("a")))
    world.telegram.fail["sendSticker"] = TelegramRejected(400)
    world.claude.will("ha", sticker="😂")
    world.writes(MIRA, "hi")
    world.settle()
    world.wait(5)
    assert world.cards() == [f"Draft for Mira\n\n{NO_STICKER}\n\nha"] and world.events("sticker_refused")
    del world.telegram.fail["sendSticker"]
    world.tap("Send")
    assert world.got() == ["ha"]
    world.telegram.fail["sendSticker"] = TelegramRejected(400)
    world.claude.will(sticker="😂")
    world.writes(MIRA, "again")
    world.settle()
    world.wait(5)
    assert world.cards() == ["Draft for Mira\n\n😂"]


def test_the_sticker_goes_away_with_its_card_and_is_shown_once_after_a_stop(world: World) -> None:
    world.push("business_message", world.message(MIRA, 1001, sticker=sticker("a")))
    world.telegram.fail["sendMessage"] = OSError()
    world.claude.will("ha", sticker="😂")
    world.writes(MIRA, "hi")
    world.settle()
    world.wait(5)
    del world.telegram.fail["sendMessage"]
    world.start()
    world.settle()
    assert [world.told[-2], world.own_part()] == ["STICKER id-a", "Draft for Mira\n\nha\n\nThen the sticker above."]
    assert world.told.count("STICKER id-a") == 1
    world.owner_writes(MIRA, "ha")
    world.settle()
    assert "STICKER id-a" not in world.told


def test_an_unclear_sticker_is_named_and_the_rest_keeps_it(world: World) -> None:
    world.push("business_message", world.message(MIRA, 1001, sticker=sticker("a")))
    world.claude.will("ha", sticker="😂")
    world.writes(MIRA, "hi")
    world.settle()
    world.wait(5)
    world.telegram.goes = [Goes(), Goes(False, TelegramRejected(429))]
    world.tap("Send")
    assert world.cards() == ["Draft for Mira\n\nOnly 1 of 2 messages went out. This is the rest.\n\nThe sticker above."]
    world.telegram.goes = [Goes(True, TelegramUnknown("x"))]
    world.tap("Send")
    assert "I can't tell if this arrived:\n\n[sticker 😂]" in world.cards()[0]
    assert world.got() == ["ha", "id-a"]


def test_a_stop_while_a_pack_is_stored_loses_no_pack_from_before(world: World, stop: Stop) -> None:
    pack(world, sticker("cat"))
    pack(world, sticker("dog", "👍"), name="Dogs")
    gives(world, sticker("cat", set_name="Cats"))
    file, stops = world.data / "shared/stickers.json", 0
    before = file.read_text()
    for nth in range(1, 9):
        stop.at_write(nth, False)
        gives(world, sticker("dog", set_name="Dogs"))
        if file.read_text() == before:  # It stopped before this file, or at it.
            stops += 1
            stop.restart()
            gives(world, sticker("dog", set_name="Dogs"))
        assert "id-cat" in file.read_text() and "id-dog" in file.read_text()
        file.write_text(before)
        stop.restart()
    assert stops == 2  # The number of the update comes first, and then this file.
