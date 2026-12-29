"""The owner gives the bot packs, and one message says which ones it has now, and which it couldn't get."""

import pytest

from raven.telegram.api import TelegramError, TelegramNotReachedError
from tests.raven.harness import Harness
from tests.raven.stickers.test_descriptions import pack

NEWS = "Your sticker packs"


def named(harness: Harness, title: str, *stickers: str) -> str:
    """A pack in Telegram with this title. Returns its name."""
    name = f"{title}_by_someone"
    pack(harness, *(stickers or (f"{title}-1", f"{title}-2")), name=name)
    harness.telegram.packs[name]["title"] = title
    return name


def sends(harness: Harness, name: str) -> int:
    """The owner sends a sticker of this pack. Returns the number of their message."""
    harness.push_to_bot(sticker={"file_id": "x", "file_unique_id": "x", "emoji": "😂", "set_name": name})
    return harness.telegram._id


def news(harness: Harness) -> list[str]:
    return [told for told in harness.told if told.startswith(NEWS)]


def test_some_packs_leave_one_message_that_names_them_and_no_sticker(harness: Harness) -> None:
    before, sent = len(harness.told), []
    for number in range(3):
        sent.append(sends(harness, named(harness, f"Pack {number}")))
        harness.wait(30)
    [text] = news(harness)
    assert len(harness.told) == before + 1
    assert [f"Pack {number}, 2 stickers" in text for number in range(3)] == [True] * 3
    assert set(sent) <= harness.telegram.deleted
    assert sum(sound.startswith(NEWS) for sound in harness.telegram.sounds) == 1  # The rest are edits.


def test_it_says_which_pack_failed_and_why_and_that_sticker_stays(harness: Harness) -> None:
    sends(harness, named(harness, "Cats"))
    gone = sends(harness, "Gone_pack")
    harness.settle()
    [text] = news(harness)
    assert "Cats, 2 stickers" in text and "Gone_pack: Telegram doesn't have this pack" in text
    assert gone not in harness.telegram.deleted
    named(harness, "Emoji")
    harness.telegram.packs["Emoji_by_someone"]["stickers"] = [{"type": "custom_emoji", "emoji": "x"}]
    sends(harness, "Emoji_by_someone")
    harness.push_to_bot(sticker={"file_id": "x", "file_unique_id": "x", "emoji": "🐸"})
    harness.settle()
    [text] = news(harness)
    assert "Emoji: there is no sticker in it that I can send" in text
    assert "The sticker 🐸: it isn't in a pack" in text and "Cats, 2 stickers" in text


def test_a_pack_that_failed_for_now_is_named_as_added_once_it_works(harness: Harness) -> None:
    name = named(harness, "Cats")
    harness.telegram.fail["getStickerSet"] = TelegramNotReachedError("x")
    sends(harness, name)
    harness.settle()
    assert "Cats_by_someone: Telegram didn't answer. Send me the sticker again" in news(harness)[0]
    del harness.telegram.fail["getStickerSet"]
    sends(harness, name)
    harness.settle()
    [text] = news(harness)
    assert "Cats, 2 stickers" in text and "didn't answer" not in text


def test_the_same_pack_twice_changes_nothing_and_makes_no_sound(harness: Harness) -> None:
    name = named(harness, "Cats")
    sends(harness, name)
    harness.settle()
    first = max(harness.telegram.bot_chat)
    harness.telegram.sounds.clear()
    sends(harness, name)
    harness.settle()
    assert first in harness.telegram.bot_chat and len(news(harness)) == 1 and harness.telegram.sounds == []


@pytest.mark.parametrize(("error", "seconds"), [(TelegramNotReachedError("x"), 0), (None, 24 * 3600)])
def test_a_pack_that_is_there_is_never_said_to_be_missing(
    harness: Harness, error: TelegramError | None, seconds: int
) -> None:
    name = named(harness, "Cats")
    sends(harness, name)
    harness.settle()
    harness.wait(seconds)
    if error:
        harness.telegram.fail["getStickerSet"] = error
    else:
        harness.telegram.packs[name]["stickers"] = []
    second = sends(harness, name)
    harness.settle()
    [text] = news(harness)
    assert "Added\nCats, 2 stickers" in text and "Not added" not in text
    assert second in harness.telegram.deleted


def test_later_packs_get_a_new_message_and_the_old_one_goes(harness: Harness) -> None:
    sends(harness, named(harness, "Cats"))
    harness.settle()
    first = max(harness.telegram.bot_chat)
    harness.wait(10 * 60)
    sends(harness, named(harness, "Dogs"))
    harness.settle()
    [text] = news(harness)
    assert "Dogs" in text and "Cats" not in text and max(harness.telegram.bot_chat) != first


def test_the_owner_hears_it_also_if_telegram_was_away_or_the_app_stopped(harness: Harness) -> None:
    harness.telegram.fail["sendMessage"] = TelegramNotReachedError("x")
    sends(harness, named(harness, "Cats"))
    harness.settle()
    assert news(harness) == []
    harness.start()
    del harness.telegram.fail["sendMessage"]
    harness.settle()
    assert "Cats, 2 stickers" in news(harness)[0]
