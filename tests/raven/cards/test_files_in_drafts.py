"""Which attachments a draft takes into account, and what the card says about the others. A stranger sends them, and nobody
asks the owner first. `test_drafts.py` has the ones that Claude sees."""

from typing import Any

import pytest

from raven.chats.state import Message
from raven.core.events import By
from raven.core.files import write_lines
from raven.telegram.api import TelegramNotReached, TelegramRejected
from tests.raven.fake_telegram import OWNER
from tests.raven.made_up_files import PDF, PNG
from tests.raven.world import MIRA, OWEN, World

Json = dict[str, Any]


def given(world: World, index: int = -1) -> list[int]:
    """The messages of the attachments that a side session for a card got."""
    return [each["number"] for each in world.claude.requests[index].data.get("attachments", [])]


def quiet(world: World) -> None:
    world.settle()
    world.wait(5)


def test_a_draft_gets_no_attachment_of_another_chat(world: World) -> None:
    theirs = {name: world.sends_file(who, PNG)["message_id"] for name, who in (("Owen", OWEN), ("Mira", MIRA))}
    quiet(world)
    assert [given(world, n) for n in (0, 1)] == [[theirs[each.data["person"]]] for each in world.claude.requests]


def test_what_the_owner_sent_last_counts_too_and_what_they_answered_does_not(world: World) -> None:
    """The person's words are about it: "so cute!!"."""
    world.sends_file(MIRA, TelegramRejected(400))
    body = world.message(MIRA, OWNER, **world.file(PNG))
    world.push("business_message", body)
    world.owner_writes(MIRA, "my new dog")
    world.draft("ikr", text="so cute!!")
    assert given(world) == [body["message_id"]] and world.cards() == ["Draft for Mira\n\nikr"]


def test_voice_messages_do_not_push_a_photo_out_and_the_card_has_no_line_about_them(world: World) -> None:
    photo = world.sends_file(MIRA, PNG, caption="look at this!!")["message_id"]
    for _ in range(6):
        world.sends(MIRA, **world.attachment("voice", b"OggS", duration=4))
    quiet(world)
    assert given(world) == [photo] and world.cards() == ["Draft for Mira\n\ndraft 1"]


@pytest.mark.parametrize(
    ("content", "name", "why"),
    [
        (TelegramRejected(400), "", "the photo: Telegram doesn't have it any more"),
        (TelegramNotReached("made up"), "", "the photo: Telegram didn't answer in time."),
        (b"x" * (20 * 1024 * 1024 + 1), "a.txt", "the file: it is larger than 20 MB"),
        (b"PK\x03\x04MADE-UP", "a.zip", "the file: it is damaged"),
    ],
)
def test_the_draft_comes_without_what_cannot_be_opened_and_says_so(
    world: World, content: bytes | BaseException, name: str, why: str
) -> None:
    world.claude.will("nice one")
    world.sends_file(MIRA, content, name)
    quiet(world)
    [card] = world.cards()
    _, note, bubble = card.split("\n\n")
    assert note.startswith(f"I couldn't open {why}") and bubble == "nice one" and "ask again" not in note
    assert world.events("file_not_opened") and "Send" in world.labels()


def test_a_question_says_it_too(world: World) -> None:
    world.claude.will_ask("What is in the photo?")
    world.sends_file(MIRA, TelegramRejected(400))
    quiet(world)
    assert "What is in the photo?\n\nI couldn't open the photo: " in world.cards()[0]


def test_the_owner_hears_it_also_if_a_message_came_meanwhile(world: World) -> None:
    world.sends_file(MIRA, TelegramRejected(400))
    world.settle()
    world.claude.hold()
    world.wait(5)
    world.writes(MIRA, "look at this!!")
    world.settle()
    world.claude.release()
    quiet(world)
    assert "I couldn't open the photo: Telegram doesn't have it any more" in world.cards()[0]
    assert len(world.telegram.downloads) == 1


def test_a_photo_from_before_the_first_start_is_only_a_label_and_the_card_says_so(world: World) -> None:
    world.draft("hm")
    old = Message(id=1, at=int(world.now - 3600), by=By.PERSON, text="[photo] is this yours?")
    write_lines(world.data / f"chats/{MIRA}/history.jsonl", [old])
    world.start()
    world.draft("maybe", text="hello?")
    [card] = world.cards()
    assert card == (
        "Draft for Mira\n\nI couldn't open the photo: it is from before I was connected, and Telegram gives me nothing "
        "older.\nIf what's in there matters for the reply, tell me.\n\nmaybe"
    )


def test_a_typed_label_is_no_photo(world: World) -> None:
    world.draft("which photo?", text="[photo]")
    assert given(world) == [] and world.cards() == ["Draft for Mira\n\nwhich photo?"]


def test_an_edit_that_brings_another_one_counts(world: World) -> None:
    body = world.sends_file(MIRA, TelegramRejected(400))
    quiet(world)
    world.push("edited_business_message", {**body, **world.file(PNG)})
    quiet(world)
    assert given(world) == [body["message_id"]] and "couldn't" not in world.cards()[0]


def test_the_name_of_a_file_in_the_chat_is_no_new_link(world: World) -> None:
    world.claude.will("got notes.md, thx. see evil.com/x")
    world.sends_file(MIRA, PDF, "notes.md")
    quiet(world)
    assert "got notes.md, thx. see evil. com/x" in world.cards()[0]
