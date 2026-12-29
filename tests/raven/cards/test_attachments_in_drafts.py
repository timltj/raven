"""Which attachments a draft takes into account, and what the card says about the others. A stranger sends them, and nobody
asks the owner first. `test_drafts.py` has the ones that Claude sees."""

import pytest

from raven.chats.state import Message
from raven.core.events import By
from raven.core.storage import write_lines
from raven.telegram.api import TelegramRejectedError
from tests.raven.fake_telegram import OWNER
from tests.raven.harness import MIRA, OWEN, Harness
from tests.raven.sample_files import PDF, PNG


def given(harness: Harness, index: int = -1) -> list[int]:
    """The messages of the attachments that a side session for a card got."""
    return [each["number"] for each in harness.claude.requests[index].data.get("attachments", [])]


def quiet(harness: Harness) -> None:
    harness.settle()
    harness.wait(5)


def test_a_draft_gets_no_attachment_of_another_chat(harness: Harness) -> None:
    theirs = {name: harness.sends_file(who, PNG)["message_id"] for name, who in (("Owen", OWEN), ("Mira", MIRA))}
    quiet(harness)
    assert [given(harness, n) for n in (0, 1)] == [[theirs[each.data["person"]]] for each in harness.claude.requests]


def test_what_the_owner_sent_last_counts_too_and_what_they_answered_does_not(harness: Harness) -> None:
    """The person's words are about it: "so cute!!"."""
    harness.sends_file(MIRA, TelegramRejectedError(400))
    body = harness.message(MIRA, OWNER, **harness.file(PNG))
    harness.push("business_message", body)
    harness.owner_writes(MIRA, "my new dog")
    harness.draft("ikr", text="so cute!!")
    assert given(harness) == [body["message_id"]] and harness.cards() == ["Draft for Mira\n\nikr"]


def test_voice_messages_do_not_push_a_photo_out_and_the_card_has_no_line_about_them(harness: Harness) -> None:
    photo = harness.sends_file(MIRA, PNG, caption="look at this!!")["message_id"]
    for _ in range(6):
        harness.sends(MIRA, **harness.attachment("voice", b"OggS", duration=4))
    quiet(harness)
    assert given(harness) == [photo] and harness.cards() == ["Draft for Mira\n\ndraft 1"]


@pytest.mark.parametrize(
    ("content", "name", "why"),
    [
        (TelegramRejectedError(400), "", "the photo: Telegram doesn't have it any more"),
        (b"PK\x03\x04MADE-UP", "a.zip", "the file: it is damaged"),
    ],
)
def test_the_draft_comes_without_what_cannot_be_opened_and_says_so(
    harness: Harness, content: bytes | BaseException, name: str, why: str
) -> None:
    harness.claude.will("nice one")
    harness.sends_file(MIRA, content, name)
    quiet(harness)
    [card] = harness.cards()
    _, note, bubble = card.split("\n\n")
    assert note.startswith(f"I couldn't open {why}") and bubble == "nice one" and "ask again" not in note
    assert harness.events("file_not_opened") and "Send" in harness.labels()


def test_a_photo_from_before_the_first_start_is_only_a_label_and_the_card_says_so(harness: Harness) -> None:
    harness.draft("hm")
    old = Message(id=1, at=int(harness.now - 3600), by=By.PERSON, text="[photo] is this yours?")
    write_lines(harness.data / f"chats/{MIRA}/history.jsonl", [old])
    harness.start()
    harness.draft("maybe", text="hello?")
    [card] = harness.cards()
    assert card == (
        "Draft for Mira\n\nI couldn't open the photo: it is from before I was connected, and Telegram gives me nothing "
        "older.\nIf what's in there matters for the reply, tell me.\n\nmaybe"
    )


def test_the_name_of_a_file_in_the_chat_is_no_new_link(harness: Harness) -> None:
    harness.claude.will("got notes.md, thx. see evil.com/x")
    harness.sends_file(MIRA, PDF, "notes.md")
    quiet(harness)
    assert "got notes.md, thx. see evil. com/x" in harness.cards()[0]
