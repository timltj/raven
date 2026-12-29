"""Which stickers a draft can have: the ones that the owner uses in that chat, and the packs that they gave the bot."""

from typing import Any

from raven.cards.cards import NO_STICKER
from raven.telegram.api import TelegramRejectedError, TelegramUnknownError
from tests.raven.fake_telegram import Goes
from tests.raven.harness import MIRA, OWEN, Harness
from tests.raven.sample_files import PNG


def sticker(name: str, emoji: str = "😂", kind: str = "regular", **extra: Any) -> dict[str, Any]:
    return {"file_id": f"id-{name}", "file_unique_id": f"file-{name}", "type": kind, "emoji": emoji, **extra}


def pack(harness: Harness, *stickers: dict[str, Any], name: str = "Cats") -> None:
    harness.telegram.packs[name] = {"name": name, "title": "HUSH", "stickers": list(stickers)}


def gives(harness: Harness, one: dict[str, Any]) -> None:
    """The owner sends the bot a sticker."""
    harness.push("message", {**harness.message(1001, 1001), "sticker": one})
    harness.settle()


def test_the_owner_sees_the_sticker_and_then_it_goes_out_last(harness: Harness) -> None:
    pack(harness, sticker("cat"), sticker("dog", "👍"))
    gives(harness, sticker("cat", set_name="Cats"))
    assert "2 stickers" in harness.told[-1] and harness.events("pack_added")
    harness.claude.will("nooo", sticker="👍")
    harness.writes(MIRA, "i fell")
    harness.settle()
    harness.wait(5)
    assert harness.claude.requests[-1].data["sticker_emojis"] == {"owner_uses_here": [], "others": ["😂", "👍"]}
    assert [harness.told[-2], harness.own_part()] == [
        "STICKER id-dog",
        "Draft for Mira\n\nnooo\n\nThen the sticker above.",
    ]
    assert [sound for sound in harness.telegram.sounds if sound == "STICKER"] == []
    harness.tap("Send")
    assert harness.got() == ["nooo", "id-dog"] and "STICKER id-dog" not in harness.told
    harness.draft("ok", text="haha")
    assert ("owner, not their words", "[sticker 👍]") in harness.asked()


def test_a_sticker_that_they_use_is_known_in_that_chat_only(harness: Harness) -> None:
    harness.push("business_message", harness.message(MIRA, 1001, sticker=sticker("inside-joke", "🐸")))
    harness.push("business_message", harness.message(OWEN, OWEN, sticker=sticker("of-owen", "🐙")))
    harness.telegram.files["id-of-owen"] = PNG
    harness.settle()
    harness.wait(5)
    assert (
        harness.claude.requests[-1].data["person"] == "Owen"
        and "sticker_emojis" not in harness.claude.requests[-1].data
    )
    harness.claude.will(sticker="🐸")
    harness.writes(OWEN, "hi")
    harness.settle()
    harness.wait(5)
    assert harness.cards("Owen") == ["Draft for Owen\n\n🐸"]  # Not the sticker of the other chat, so only the emoji.
    harness.claude.will(sticker="🐸")
    harness.writes(MIRA, "hi")
    harness.settle()
    harness.wait(5)
    assert harness.claude.requests[-1].data["sticker_emojis"] == {"owner_uses_here": ["🐸"], "others": []}
    assert harness.cards() == ["Draft for Mira\n\nThe sticker above."]
    assert harness.labels()[-3:] == ["Send", "Say what to change", "Dismiss"]  # There is no text to copy.
    harness.tap("Send")
    assert harness.got() == ["id-inside-joke"]


def test_their_latest_sticker_for_an_emoji_comes_before_the_pack(harness: Harness) -> None:
    pack(harness, sticker("pack"))
    gives(harness, sticker("pack", set_name="Cats"))
    for name in ("old", "new"):
        harness.push("business_message", harness.message(MIRA, 1001, sticker=sticker(name)))
    harness.claude.will("ha", sticker="😂")
    harness.writes(MIRA, "hi")
    harness.settle()
    harness.wait(5)
    assert "STICKER id-new" in harness.told


def test_what_they_forward_or_what_the_app_sent_is_not_their_choice(harness: Harness) -> None:
    harness.push("business_message", harness.message(MIRA, 1001, sticker=sticker("a"), forward_origin={}))
    harness.push("business_message", harness.message(MIRA, 1001, sticker=sticker("b"), sender_business_bot={}))
    harness.draft("yo")
    assert "sticker_emojis" not in harness.claude.requests[-1].data


def test_a_heart_is_found_however_it_is_written(harness: Harness) -> None:
    harness.push("business_message", harness.message(MIRA, 1001, sticker=sticker("heart", "❤️")))
    harness.claude.will("aw", sticker="❤")
    harness.writes(MIRA, "hi")
    harness.settle()
    harness.wait(5)
    assert "STICKER id-heart" in harness.told


def test_a_sticker_that_the_owner_cannot_see_is_not_sent(harness: Harness) -> None:
    harness.push("business_message", harness.message(MIRA, 1001, sticker=sticker("a")))
    harness.telegram.fail["sendSticker"] = TelegramRejectedError(400)
    harness.claude.will("ha", sticker="😂")
    harness.writes(MIRA, "hi")
    harness.settle()
    harness.wait(5)
    assert harness.cards() == [f"Draft for Mira\n\n{NO_STICKER}\n\nha"] and harness.events("sticker_refused")
    del harness.telegram.fail["sendSticker"]
    harness.tap("Send")
    assert harness.got() == ["ha"]
    harness.telegram.fail["sendSticker"] = TelegramRejectedError(400)
    harness.claude.will(sticker="😂")
    harness.writes(MIRA, "again")
    harness.settle()
    harness.wait(5)
    assert harness.cards() == ["Draft for Mira\n\n😂"]


def test_the_sticker_goes_away_with_its_card_and_is_shown_once_after_a_stop(harness: Harness) -> None:
    harness.push("business_message", harness.message(MIRA, 1001, sticker=sticker("a")))
    harness.telegram.fail["sendMessage"] = OSError()
    harness.claude.will("ha", sticker="😂")
    harness.writes(MIRA, "hi")
    harness.settle()
    harness.wait(5)
    del harness.telegram.fail["sendMessage"]
    harness.start()
    harness.settle()
    assert [harness.told[-2], harness.own_part()] == ["STICKER id-a", "Draft for Mira\n\nha\n\nThen the sticker above."]
    assert harness.told.count("STICKER id-a") == 1
    harness.owner_writes(MIRA, "ha")
    harness.settle()
    assert "STICKER id-a" not in harness.told


def test_an_unclear_sticker_is_named_and_the_rest_keeps_it(harness: Harness) -> None:
    harness.push("business_message", harness.message(MIRA, 1001, sticker=sticker("a")))
    harness.claude.will("ha", sticker="😂")
    harness.writes(MIRA, "hi")
    harness.settle()
    harness.wait(5)
    harness.telegram.goes = [Goes(), Goes(False, TelegramRejectedError(429))]
    harness.tap("Send")
    assert harness.cards() == [
        "Draft for Mira\n\nOnly 1 of 2 messages went out. This is the rest.\n\nThe sticker above."
    ]
    harness.telegram.goes = [Goes(True, TelegramUnknownError("x"))]
    harness.tap("Send")
    assert "I can't tell if this arrived:\n\n[sticker 😂]" in harness.cards()[0]
    assert harness.got() == ["ha", "id-a"]
