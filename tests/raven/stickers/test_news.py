"""The owner gives the bot packs, and one message says which ones it has now, and which it couldn't get."""

import pytest

from raven.telegram.api import TelegramError, TelegramNotReached, TelegramRejected
from tests.raven.stickers.test_looks import pack
from tests.raven.world import World

NEWS = "Your sticker packs"


def named(world: World, title: str, *stickers: str) -> str:
    """A pack in Telegram with this title. Returns its name."""
    name = f"{title}_by_someone"
    pack(world, *(stickers or (f"{title}-1", f"{title}-2")), name=name)
    world.telegram.packs[name]["title"] = title
    return name


def sends(world: World, name: str) -> int:
    """The owner sends a sticker of this pack. Returns the number of their message."""
    world.push_to_bot(sticker={"file_id": "x", "file_unique_id": "x", "emoji": "😂", "set_name": name})
    return world.telegram._id


def news(world: World) -> list[str]:
    return [told for told in world.told if told.startswith(NEWS)]


def test_ten_packs_leave_one_message_that_names_them_and_no_sticker(world: World) -> None:
    before, sent = len(world.told), []
    for number in range(10):
        sent.append(sends(world, named(world, f"Pack {number}")))
        world.wait(30)
    [text] = news(world)
    assert len(world.told) == before + 1
    assert [f"Pack {number}, 2 stickers" in text for number in range(10)] == [True] * 10
    assert set(sent) <= world.telegram.deleted
    assert sum(sound.startswith(NEWS) for sound in world.telegram.sounds) == 1  # The rest are edits.


def test_packs_that_come_all_at_once_are_one_message_too(world: World) -> None:
    sent = [sends(world, named(world, f"Pack {number}")) for number in range(10)]
    world.settle()
    assert "Pack 0" in news(world)[0] and "Pack 9" in news(world)[0] and len(news(world)) == 1
    assert set(sent) <= world.telegram.deleted


def test_it_says_which_pack_failed_and_why_and_that_sticker_stays(world: World) -> None:
    sends(world, named(world, "Cats"))
    gone = sends(world, "Gone_pack")
    world.settle()
    [text] = news(world)
    assert "Cats, 2 stickers" in text and "Gone_pack: Telegram doesn't have this pack" in text
    assert gone not in world.telegram.deleted
    named(world, "Emoji")
    world.telegram.packs["Emoji_by_someone"]["stickers"] = [{"type": "custom_emoji", "emoji": "x"}]
    sends(world, "Emoji_by_someone")
    world.push_to_bot(sticker={"file_id": "x", "file_unique_id": "x", "emoji": "🐸"})
    world.settle()
    [text] = news(world)
    assert "Emoji: there is no sticker in it that I can send" in text
    assert "The sticker 🐸: it isn't in a pack" in text and "Cats, 2 stickers" in text


@pytest.mark.parametrize("error", [TelegramNotReached("x"), TelegramRejected(429)])
def test_a_pack_that_failed_for_now_is_named_as_added_once_it_works(world: World, error: TelegramError) -> None:
    name = named(world, "Cats")
    world.telegram.fail["getStickerSet"] = error
    sends(world, name)
    world.settle()
    assert "Cats_by_someone: Telegram didn't answer. Send me the sticker again" in news(world)[0]
    del world.telegram.fail["getStickerSet"]
    sends(world, name)
    world.settle()
    [text] = news(world)
    assert "Cats, 2 stickers" in text and "didn't answer" not in text


def test_the_same_pack_twice_changes_nothing_and_makes_no_sound(world: World) -> None:
    name = named(world, "Cats")
    sends(world, name)
    world.settle()
    first = max(world.telegram.bot_chat)
    world.telegram.sounds.clear()
    sends(world, name)
    world.settle()
    assert first in world.telegram.bot_chat and len(news(world)) == 1 and world.telegram.sounds == []


@pytest.mark.parametrize("error", [TelegramNotReached("x"), TelegramRejected(429), TelegramRejected(400), None])
@pytest.mark.parametrize("seconds", [0, 24 * 3600])
def test_a_pack_that_is_there_is_never_said_to_be_missing(
    world: World, error: TelegramError | None, seconds: int
) -> None:
    name = named(world, "Cats")
    sends(world, name)
    world.settle()
    world.wait(seconds)
    if error:
        world.telegram.fail["getStickerSet"] = error
    else:
        world.telegram.packs[name]["stickers"] = []
    second = sends(world, name)
    world.settle()
    [text] = news(world)
    assert "Added\nCats, 2 stickers" in text and "Not added" not in text
    assert second in world.telegram.deleted


def test_later_packs_get_a_new_message_and_the_old_one_goes(world: World) -> None:
    sends(world, named(world, "Cats"))
    world.settle()
    first = max(world.telegram.bot_chat)
    world.wait(10 * 60)
    sends(world, named(world, "Dogs"))
    world.settle()
    [text] = news(world)
    assert "Dogs" in text and "Cats" not in text and max(world.telegram.bot_chat) != first


def test_the_message_comes_again_if_telegram_deleted_it(world: World) -> None:
    sends(world, named(world, "Cats"))
    world.settle()
    world.telegram.owner_deletes(max(world.telegram.bot_chat))
    sends(world, named(world, "Dogs"))
    world.settle()
    assert "Cats" in news(world)[0] and "Dogs" in news(world)[0]


def test_the_owner_hears_it_also_if_telegram_was_away_or_the_app_stopped(world: World) -> None:
    world.telegram.fail["sendMessage"] = TelegramNotReached("x")
    sends(world, named(world, "Cats"))
    world.settle()
    assert news(world) == []
    world.start()
    del world.telegram.fail["sendMessage"]
    world.settle()
    assert "Cats, 2 stickers" in news(world)[0]


def test_many_packs_with_long_names_still_fit_in_a_message(world: World) -> None:
    for number in range(60):
        sends(world, named(world, f"{number} " + "🐸" * 60, f"s{number}"))
    world.settle()
    [text] = news(world)
    assert "59 🐸" in text and "more" in text
