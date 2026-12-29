"""Which messages come in, and what is gone from them."""

from datetime import datetime, timedelta

import pytest

from tests.raven.fake_telegram import OWNER
from tests.raven.world import MIRA, OWEN
from tests.raven_import.made_up import Move, forwarded


def test_phone_numbers_addresses_and_surnames_are_gone(move: Move) -> None:
    """The surnames are only in the field with the sender of a message."""
    move.export.says(OWEN, OWEN, 111, "2026-12-25 10:00", "Fakename here, +47 9123 4567 or owen@example.com")
    move.export.says(OWEN, OWNER, 112, "2026-12-25 10:01", "ok ownsurname Owen Theo")
    move.export.says(MIRA, MIRA, 113, "2026-12-25 11:00", "testsurname again")
    move.save()
    move.run("list")
    move.owner_checks()
    move.run("fill")
    stored = move.stored().casefold()  # Before Claude gets any of it.
    assert [word for word in ("testsurname", "fakename", "9123", "example.com", "ownsurname") if word in stored] == []
    assert "REFUSED" not in move.run("two")
    assert move.given(OWEN)[2:] == [
        ("person", "[surname removed] here, [number removed] or [email removed]"),
        ("owner", "ok [surname removed] Owen Theo"),
    ]
    assert move.given(MIRA)[3:] == [("person", "[surname removed] again")]


def test_every_later_word_of_a_name_counts_as_a_surname(move: Move) -> None:
    """The export doesn't say where the first name ends. An emoji is no name."""
    move.export.chats[OWEN].title = move.export.chats[OWEN].names[OWEN] = "🌵 Wei Ming Fakename"
    move.export.says(OWEN, OWEN, 111, "2026-12-25 10:00", "it's Wei Ming fakename")
    move.fill()
    assert "it's Wei [surname removed] [surname removed]" in move.stored() and '"name":"Wei"' in move.stored()


def test_someone_whose_name_has_no_letter_has_no_name(move: Move) -> None:
    move.export.chats[MIRA].title = move.export.chats[MIRA].names[MIRA] = "🌵"
    move.fill()
    assert move.stored().count('"name":"Someone"') == 1


def test_a_longer_first_name_is_right_again_once_the_person_writes(move: Move) -> None:
    move.export.chats[OWEN].title = move.export.chats[OWEN].names[OWEN] = "Owen Lou Fakename"
    move.fill()
    world = move.start()
    for text in ("Lou here", "Fakename too"):
        body = world.message(OWEN, OWEN, text=text)
        body["chat"].update(first_name="Owen Lou", last_name="Fakename")
        world.push("business_message", body)
    world.settle()
    world.wait(5)
    assert world.asked()[-2:] == [("person", "Lou here"), ("person", "[surname removed] too")]


@pytest.mark.parametrize(
    ("content", "text"),
    [
        ('<a class="photo_wrap clearfix pull_left" href="x"><img class="photo"></a>', "[photo]"),
        ('<a class="photo_wrap"></a><div class="text">my <strong>cat</strong><br>ok</div>', "[photo] my cat\nok"),
        ('<div class="sticker_wrap clearfix pull_left"></div>', "[sticker]"),
        ('<a class="video_file_wrap clearfix pull_left round"></a>', "[video message]"),
        ('<a class="video_file_wrap clearfix pull_left"></a>', "[video]"),
        ('<a class="media media_voice_message"><div class="title bold">SECRET</div></a>', "[voice message]"),
        ('<div class="media media_contact"><div class="name bold">SECRET</div></div>', "[contact]"),
        ('<div class="something new">SECRET</div>', "[a message that I can't read]"),
        (forwarded("SECRET", "sale", author=OWNER), "sale"),
    ],
)
def test_content_that_is_no_text_has_a_label(move: Move, content: str, text: str) -> None:
    move.export.says(OWEN, OWEN, 111, "2026-12-25 10:00", content)
    move.export.says(OWEN, OWEN, 112, "2026-12-25 10:01", content)
    move.fill()
    assert move.given(OWEN)[-2:] == [("person", text)] * 2 and "SECRET" not in move.stored()


def test_a_forwarded_text_doesnt_count_as_their_words(move: Move) -> None:
    move.export.says(OWEN, OWNER, 111, "2026-12-25 10:00", forwarded("Harbour Weekly", "a"))
    move.export.says(OWEN, OWNER, 112, "2026-12-25 10:01", "b")
    move.export.says(OWEN, OWEN, 113, "2026-12-25 10:01", "c")
    move.export.says(OWEN, OWNER, 114, "2026-12-25 10:01", "d", via=" via @gif")
    move.fill()
    assert [sender for sender, _ in move.given(OWEN)[-4:]] == [
        "owner, not their words",
        "owner",
        "person",
        "owner, not their words",
    ]


def test_the_pages_of_a_chat_and_their_parts_come_in_their_order(move: Move) -> None:
    move.export.page_size, move.export.part_size = 1, 7
    for number in range(12):
        move.export.says(OWEN, OWEN, 200 + number, "2026-12-25 10:00", f"é🌵 {number}")
    move.fill()
    assert [text for _, text in move.given(OWEN)[2:]] == [f"é🌵 {number}" for number in range(12)]


def test_up_to_2000_messages_of_12_months_wait_for_claude_and_200_stay(move: Move) -> None:
    move.export.chats[OWEN].said.clear()
    move.export.says(OWEN, OWNER, 90, "2025-12-24 23:00", "TOO-OLD")
    move.export.says(OWEN, OWEN, 91, "2025-12-25 00:00", "NOT-TOO-OLD")
    move.save()
    move.run("list")
    move.owner_checks()
    move.run("fill")
    assert move.stored().count("TOO-OLD") == 1
    move.start_again()
    for number in range(2100):
        when = datetime(2026, 12, 21, 11) + timedelta(minutes=number)
        move.export.says(OWEN, OWEN, 1000 + number, f"{when:%Y-%m-%d %H:%M}", f"word{number}.")
    move.save()
    move.run("list")
    move.owner_checks()
    move.run("fill")
    assert move.stored().count("word") == 2000 and "TOO-OLD" not in move.stored()
    move.run("two")
    assert move.stored().count("word") == 200
