"""Who can come in, and that nobody does before the owner has looked at the list."""

import shutil

import pytest

from tests.raven.fake_telegram import OWNER
from tests.raven.world import MIRA, MIRA_TWO, OWEN, PRIYA
from tests.raven_import.made_up import Move


def names(move: Move) -> list[str]:
    """The names on the list."""
    move.save()
    move.run("list")
    return [line.split(":")[0] for line in move.people.read_text().splitlines()[3:]]


def test_the_list_has_the_people_with_whom_both_sides_wrote(move: Move) -> None:
    move.export.says(PRIYA, PRIYA, 120, "2026-12-25 10:00", "hello?")
    move.export.says(MIRA_TWO, OWNER, 121, "2026-12-25 10:00", "hello?")
    assert names(move) == ["Mira", "Owen"]


@pytest.mark.parametrize(("when", "comes_in"), [("2025-12-25 00:00", True), ("2025-12-24 23:59", False)])
@pytest.mark.parametrize("last", [PRIYA, OWNER])
def test_the_last_message_of_either_side_is_at_most_12_months_old(
    move: Move, when: str, comes_in: bool, last: int
) -> None:
    """The newest message of the export is from 25 Dec 2026."""
    move.export.says(PRIYA, PRIYA if last == OWNER else OWNER, 50, "2025-01-05 10:00", "hello")
    move.export.says(PRIYA, last, 51, when, "hi")
    assert ("Priya" in names(move)) is comes_in


def test_no_group_bot_channel_or_own_chat_is_on_the_list(move: Move) -> None:
    """The export doesn't say what a chat is, so it is only seen from who wrote in it."""

    def add(chat: int, title: str, *senders: int, name: str = "") -> None:
        made = move.export.chat(chat, title)
        made.names = {sender: name or title for sender in senders}
        for number, sender in enumerate(senders):
            move.export.says(chat, sender, chat * 1000 + number, "2026-12-24 10:00", "x")

    add(31, "Three writers", 5, 6, OWNER)
    add(32, "One of a group", 5, OWNER, name="Someone Else")
    add(33, "Weather Bot", 33, OWNER)
    add(34, "A channel", 34)
    add(35, "Saved Messages", OWNER)
    add(777000, "Telegram", 777000, OWNER)
    assert names(move) == ["Mira", "Owen"]


NEWER = 3 * 2**32 + 77  # The id of a newer account. Telegram for Mac writes 3 * 2**35 + 77 for it.


def newer(move: Move) -> None:
    """Someone with a newer account wrote with the owner."""
    for number, sender, text in ((120, NEWER, "x"), (121, OWNER, "y"), (122, NEWER, "z")):
        move.export.chat(NEWER, "Zed Newer")
        move.export.says(NEWER, sender, number, "2026-12-25 08:00", text)


def test_a_newer_account_comes_in_under_its_right_id(move: Move) -> None:
    newer(move)
    move.fill()
    chats = {path.name for path in (move.data / "chats").iterdir()}
    assert chats == {str(MIRA), str(OWEN), str(NEWER)}
    history = (move.data / f"chats/{NEWER}/history.jsonl").read_text()
    assert history.count("\n") == 3


def test_the_owner_can_have_a_newer_account_too(move: Move) -> None:
    move.export.owner = NEWER
    move.save()
    assert "2 people are on the list" in move.run("list")


@pytest.mark.parametrize("kind", [1, 2, 7])
def test_an_id_of_another_kind_is_no_person(move: Move, kind: int) -> None:
    newer(move)
    move.export.chats[NEWER].kind = kind
    move.save()
    assert "2 people are on the list" in (said := move.run("list")) and "0 others can't come in" in said
    move.owner_checks()
    move.run("fill")
    assert "Zed" not in move.people.read_text()


def test_someone_without_a_photo_stays_out_and_is_counted(move: Move) -> None:
    """The export has the id of an account only in the name of its photo."""
    move.export.chat(OWEN).has_photo = False
    move.save()
    assert "1 people are on the list" in (said := move.run("list")) and "1 others can't come in" in said
    move.owner_checks()
    move.run("fill")
    assert "Owen" not in move.people.read_text() and "PRIVATE-D" not in move.stored()


def test_the_list_says_how_much_space_the_attachments_take(move: Move) -> None:
    move.settings["MESSAGES_KEPT"] = "20"
    move.export.sends(OWEN, OWEN, 105, "2026-12-21 11:00", "file", b"x" * 7 * 1024 * 1024, name="a.pdf")
    for number in range(200, 220):
        move.export.says(OWEN, OWEN, number, "2026-12-21 12:00", "x")
    move.export.sends(MIRA, MIRA, 111, "2026-12-25 10:00", "file", b"x" * 3 * 1024 * 1024, name="b.pdf")
    move.export.sends(MIRA, MIRA, 112, "2026-12-25 10:00", "voice message", b"x" * 1_000_000)
    move.save()
    assert "take 3.0 MB" in move.run("list")


def test_without_any_attachment_the_list_says_so(move: Move) -> None:
    move.save()
    assert "no attachments" in move.run("list")


def test_two_people_with_one_name_can_be_told_apart(move: Move) -> None:
    move.export.says(MIRA_TWO, MIRA_TWO, 140, "2026-11-03 10:00", "a")
    move.export.says(MIRA_TWO, OWNER, 141, "2026-11-03 10:01", "b")
    move.save()
    move.run("list")
    assert "Mira: 2 messages in 12 months, the last one on 03 Nov 2026 [2044]" in move.people.read_text()
    assert "Mira: 3 messages in 12 months, the last one on 25 Dec 2026 [2001]" in move.people.read_text()


def test_nothing_is_stored_before_the_owner_has_checked_the_list(move: Move) -> None:
    move.save()
    assert "REFUSED" in move.run("fill")
    move.run("list")
    assert "haven't checked it" in move.run("fill")
    assert not move.data.exists()


def test_nothing_comes_in_of_someone_whom_the_owner_took_out(move: Move) -> None:
    move.fill("Mira")
    assert "PRIVATE-A" not in move.stored()
    assert "Mira" not in move.stored() and "PRIVATE-D" in move.stored()


def test_the_owner_can_take_someone_out_after_a_first_fill(move: Move) -> None:
    move.fill()
    move.people.write_text("\n".join(line for line in move.people.read_text().splitlines() if "Mira" not in line))
    move.run("fill")
    assert "PRIVATE-A" not in move.stored() and "PRIVATE-D" in move.stored()


@pytest.mark.parametrize(
    ("before", "after"),
    [("[2001]", "[2001"), ("[2001]", "[2003]"), (" [2002]", ""), ("NOT CHECKED YET: ", "Mira\n")],
)
def test_a_damaged_list_is_refused(move: Move, before: str, after: str) -> None:
    move.save()
    move.run("list")
    move.people.write_text(move.people.read_text().replace(before, after))
    if "NOT" not in before:
        move.owner_checks()
    assert "REFUSED" in move.run("fill") and not move.data.exists()


def test_a_second_list_never_overwrites_the_checked_one(move: Move) -> None:
    move.save()
    move.run("list")
    move.owner_checks("Mira")
    assert "REFUSED" in move.run("list") and "Mira" not in move.people.read_text()


def test_a_name_cannot_look_like_another_line(move: Move) -> None:
    """Everyone chooses their own name."""
    move.export.chats[OWEN].title = move.export.chats[OWEN].names[OWEN] = "Mira[2001]NOT\u202eCHECKED\x07YET x"
    move.save()
    move.run("list")
    text = move.people.read_text()
    assert text.count("\n") == 5 and "\u202e" not in text and "\x07" not in text
    shutil.rmtree(move.people.parent)
    move.fill("Mira[2001]")
    assert "PRIVATE-A" in move.stored() and "PRIVATE-D" not in move.stored()
