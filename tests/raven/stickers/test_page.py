"""`/stickers`: the packs that the owner gave the bot, a page for each, and the way to remove one."""

import pytest

from raven.cards.cards import NO_STICKER
from tests.raven.harness import MIRA, OWEN, Harness
from tests.raven.stickers.test_descriptions import gives, id_of, looks, pack, says, sizes
from tests.raven.stickers.test_news import named, news, sends


def has(harness: Harness, title: str, *stickers: str) -> str:
    """The owner gave the bot this pack."""
    gives(harness, name := named(harness, title, *stickers))
    return name


def removes(harness: Harness, title: str) -> None:
    harness.types("/stickers")
    harness.tap(title)
    harness.tap("Remove")
    harness.tap("Remove")


def packs(harness: Harness) -> list[str]:
    harness.types("/stickers")
    page = harness.telegram.bot_chat[max(harness.telegram.bot_chat)]
    return [row[0]["text"] for row in page["markup"]["inline_keyboard"][:-1]]


def writes(harness: Harness, person: int = MIRA) -> None:
    harness.writes(person, "hi")
    harness.settle()
    harness.wait(5)


def test_the_list_has_the_titles_and_how_many_stickers_claude_has_looked_at(harness: Harness) -> None:
    says(harness, a="a cat")
    has(harness, "Cats", "a", "b")
    says(harness)  # The second and last try with the other one.
    says(harness, c="a dog")
    has(harness, "Dogs", "c")
    assert packs(harness) == ["Dogs, 1 of 1", "Cats, 1 of 2"]  # The latest one first.
    assert "/stickers" not in harness.telegram.typed.values()


def test_an_empty_page_says_how_to_add_one(harness: Harness) -> None:
    harness.types("/stickers")
    assert harness.told[-1].startswith("No sticker packs yet\n") and "Send me a sticker" in harness.told[-1]
    assert harness.labels() == ["‹ Help"]


def test_a_pack_opens_in_telegram_and_leads_back_in_the_same_message(harness: Harness) -> None:
    name = has(harness, "Cats")
    harness.types("/stickers")
    page, _ = harness.button("Cats")
    count = len(harness.told)
    harness.tap("Cats")
    assert harness.telegram.bot_chat[page]["text"] == "Cats\n\nI've looked at all of its 2 stickers."
    assert harness.labels() == ["Open in Telegram", "Remove", "‹ All packs"]
    assert harness.button("Open in Telegram")[1] == f"https://t.me/addstickers/{name}"
    harness.tap("‹ All packs")
    assert harness.labels() == ["Cats, 2 of 2", "‹ Help"] and len(harness.told) == count


def test_the_page_of_a_pack_says_what_is_with_the_others(harness: Harness) -> None:
    says(harness)
    says(harness, a="a cat")
    harness.claude.hold()
    has(harness, "Cats", "a", "b", "c")
    harness.types("/stickers")
    harness.tap("Cats")
    assert harness.told[-1] == "Cats\n\nI've looked at 0 of its 3 stickers. I haven't got to the others yet."
    harness.claude.release()
    harness.settle()
    harness.wait(5 * 60)  # The second and last try.
    harness.types("/stickers")
    harness.tap("Cats")
    assert "1 of its 3 stickers. I couldn't tell what is on the others" in harness.told[-1]
    assert len(looks(harness)) == 2


def test_many_packs_come_in_pages_and_the_way_back_leads_to_the_right_one(harness: Harness) -> None:
    for number in range(10):
        has(harness, f"Pack {number}", f"s{number}")
    assert len(packs(harness)) == 9  # Eight of them, and the arrows.
    harness.tap("Next")
    harness.tap("Pack 0")
    harness.tap("‹ All packs")
    assert "Pack 1, 1 of 1" in harness.labels() and "Pack 9, 1 of 1" not in harness.labels()


def test_the_longest_name_of_a_pack_fits_on_a_button(harness: Harness) -> None:
    name = "x" * 64
    pack(harness, "a", name=name)
    harness.telegram.packs[name]["title"] = " \n"  # Then Telegram's name stands for it.
    gives(harness, name)
    removes(harness, "xxx")
    assert harness.labels() == ["‹ Help"]


# --- to remove one ---


def test_remove_asks_once_and_cancel_keeps_the_pack(harness: Harness) -> None:
    has(harness, "Cats")
    harness.types("/stickers")
    harness.tap("Cats")
    harness.tap("Remove")
    assert harness.told[-1].startswith("Remove Cats?\n") and harness.labels() == ["Remove", "‹ Cancel"]
    assert "If you've used one in a chat yourself, I may still suggest it there." in harness.told[-1]
    [row, _] = harness.telegram.bot_chat[max(harness.telegram.bot_chat)]["markup"]["inline_keyboard"]
    assert row[0]["style"] == "danger"
    question, yes = harness.button("Remove")
    harness.tap("‹ Cancel")
    assert "Open in Telegram" in harness.labels() and "A picture of Cats-1" in harness.stored()
    harness.tap("Remove")
    harness.tap("Remove")
    assert harness.told[-1].startswith("No sticker packs yet") and harness.labels() == ["‹ Help"]
    assert "Cats" not in (harness.data / "shared/stickers.json").read_text() and harness.events("pack_removed")
    harness.press(question, yes)  # A second tap on the same button.
    harness.settle()
    assert "gone" in harness.telegram.toasts[-1]


def test_only_what_no_other_pack_needs_is_deleted(harness: Harness) -> None:
    has(harness, "Cats", "both", "only")
    has(harness, "Dogs", "both")
    removes(harness, "Cats")
    assert "A picture of both" in harness.stored() and "A picture of only" not in harness.stored()
    assert packs(harness) == ["Dogs, 1 of 1"] and len(looks(harness)) == 1


def test_the_look_stops_and_the_answer_of_a_run_that_goes_on_is_dropped(
    harness: Harness, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("raven.stickers.descriptions.MOST_AT_ONCE", 2)
    harness.claude.hold()
    has(harness, "Cats", *(f"s{number}" for number in range(3)))
    assert len(looks(harness)) == 1
    removes(harness, "Cats")
    harness.claude.release()
    for _ in range(4):
        harness.wait(5 * 60)
    assert len(looks(harness)) == 1 and "A picture of" not in harness.stored()
    assert "described=0" in harness.events("stickers_seen")[-1]


def test_another_pack_in_the_same_run_keeps_its_answer_and_waits_for_nothing(harness: Harness) -> None:
    for title in ("Cats", "Dogs"):
        named(harness, title, *(f"{title}-{number}" for number in range(2)))
        sends(harness, f"{title}_by_someone")
    harness.claude.hold()
    harness.settle()
    assert sizes(harness) == [4]
    removes(harness, "Cats")
    harness.claude.release()
    harness.settle()
    assert (harness.data / "shared/stickers.json").read_text().count(
        "A picture of Dogs"
    ) == 2 and "A picture of Cats" not in harness.stored()


def test_no_new_draft_has_a_sticker_of_a_removed_pack(harness: Harness) -> None:
    """Also if Claude still names one that it saw in the session before."""
    name = has(harness, "Cats")
    cat = harness.telegram.packs[name]["stickers"][0]
    harness.claude.hold()
    writes(harness)  # This run knows the pack, and it goes on while the owner removes it.
    removes(harness, "Cats")
    harness.claude.release()
    for _ in range(2):
        harness.claude.will("ha", sticker=id_of(cat))
        writes(harness)
        assert harness.claude.requests[-1].options.allowed_tools == ["card"]
        assert harness.cards() == [f"Draft for Mira\n\n{NO_STICKER}\n\nha"]
        harness.tap("Send")
    assert harness.got() == ["ha", "ha"]


def test_a_draft_that_was_being_written_during_the_removal_has_none_either(harness: Harness) -> None:
    has(harness, "Cats")
    harness.claude.will("ha", sticker="😂")
    harness.claude.hold()
    writes(harness)
    removes(harness, "Cats")
    harness.claude.release()
    harness.settle()
    assert harness.cards() == [f"Draft for Mira\n\n{NO_STICKER}\n\nha"]


def test_a_card_that_waits_keeps_its_sticker(harness: Harness) -> None:
    name = has(harness, "Cats")
    cat = harness.telegram.packs[name]["stickers"][0]["file_id"]
    harness.claude.will("ha", sticker="😂")
    writes(harness)
    removes(harness, "Cats")
    harness.types("/inbox")
    harness.tap("Mira")
    assert [harness.told[-2], harness.own_part()] == [
        f"STICKER {cat}",
        "Draft for Mira\n\nha\n\nThen the sticker above.",
    ]
    harness.tap("Send")
    assert harness.got() == ["ha", cat]


def test_a_sticker_that_the_owner_used_in_a_chat_stays_usable_there(harness: Harness) -> None:
    name = has(harness, "Cats")
    cat = harness.telegram.packs[name]["stickers"][0]
    harness.push("business_message", harness.message(MIRA, 1001, sticker={**cat, "set_name": name}))
    removes(harness, "Cats")
    for person, there in ((MIRA, True), (OWEN, False)):
        harness.claude.will("ha", sticker="😂")
        writes(harness, person)
        assert (f"STICKER {cat['file_id']}" in harness.told) is there
        harness.tap("Send")
    assert harness.got() == ["ha", cat["file_id"]] and harness.got(OWEN) == ["ha"]


def test_the_message_about_new_packs_leaves_out_a_removed_one(harness: Harness) -> None:
    has(harness, "Cats")
    has(harness, "Dogs")
    removes(harness, "Cats")
    assert "Cats" not in news(harness)[0] and "Dogs" in news(harness)[0]
    harness.telegram.owner_deletes(
        next(at for at, its in harness.telegram.bot_chat.items() if its["text"] in news(harness))
    )
    removes(harness, "Dogs")
    assert news(harness) == []  # Nothing comes back only to say that a pack is gone.
