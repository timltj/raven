"""What is kept of a photo or a file in a chat: its number at Telegram, its kind and its name, and never the content."""

import json
from typing import Any

import pytest

from tests.raven.harness import MIRA, OWEN, Harness

Json = dict[str, Any]
SMALL = {"file_id": "small", "file_unique_id": "s", "width": 90, "height": 60, "file_size": 900}
LARGE = {"file_id": "large", "file_unique_id": "l", "width": 1280, "height": 960, "file_size": 90_000}
PDF = {"file_id": "doc", "file_unique_id": "d", "file_name": "homework.pdf", "file_size": 5000}


def sends(harness: Harness, person: int = OWEN, **content: Any) -> Json:
    body = harness.message(person, person, **content)
    harness.push("business_message", body)
    harness.settle()
    return body


def kept(harness: Harness, person: int = OWEN) -> list[Json]:
    path = harness.data / f"chats/{person}/history.jsonl"
    return [json.loads(line) for line in path.read_text().splitlines()]


def test_a_photo_is_kept_as_the_number_of_its_largest_picture(harness: Harness) -> None:
    sends(harness, photo=[SMALL, LARGE], caption="homework")
    [message] = kept(harness)
    assert message["text"] == "[photo] homework"
    assert message["file"] == {"id": "large", "same": "l", "kind": "photo", "size": 90_000}


def test_a_file_is_kept_with_its_name_without_private_details(harness: Harness) -> None:
    sends(harness, document={**PDF, "file_name": "Owen Fakename +47 9123 4567.pdf"})
    [message] = kept(harness)
    assert message["text"] == "[file]"
    assert message["file"] == {
        "id": "doc",
        "same": "d",
        "kind": "file",
        "name": "Owen [surname removed] [number removed].pdf",
        "size": 5000,
    }


ITS = {"file_id": "x", "file_unique_id": "y", "file_size": 3000, "thumbnail": {"file_id": "small"}}


@pytest.mark.parametrize(
    ("content", "text", "file"),
    [
        ({"video": {**ITS, "duration": 75}}, "[video]", {"kind": "video", "seconds": 75, "preview": "small"}),
        # Telegram also gives a GIF as a file.
        ({"animation": {**ITS, "duration": 3}, "document": ITS}, "[GIF]", {"kind": "gif", "seconds": 3}),
        ({"sticker": {**ITS, "is_video": True}}, "[sticker ]", {"kind": "video_sticker"}),
        (
            {"audio": {**ITS, "duration": 200, "title": "Hills", "performer": "Fakename Four"}},
            "[audio]",
            {"kind": "song", "title": "Hills", "artist": "[surname removed] Four", "seconds": 200},
        ),
    ],
)
def test_the_length_the_size_and_the_preview_of_each_kind_are_kept(
    harness: Harness, content: Json, text: str, file: Json
) -> None:
    sends(harness, **content)
    [message] = kept(harness)
    assert message["text"] == text
    assert message["file"] == {"id": "x", "same": "y", "size": 3000, "preview": "small", **file}


@pytest.mark.parametrize("wrong", ["42", 10**30])
def test_a_wrong_size_or_length_counts_as_unknown(harness: Harness, wrong: object) -> None:
    sends(harness, video={**ITS, "duration": wrong, "file_size": wrong})
    assert kept(harness)[0]["file"].keys() == {"id", "same", "kind", "preview"}


@pytest.mark.parametrize(
    ("content", "text"),
    [
        (
            {"contact": {"phone_number": "+47 9123 4567", "first_name": "Ada", "last_name": "Pretend"}},
            "[contact] Ada",
        ),
        (
            {"venue": {"title": "Cafe Made-Up", "address": "Long Road 1"}, "location": {"latitude": 1, "longitude": 1}},
            "[location] Cafe Made-Up, Long Road 1",
        ),
        ({"poll": {"question": "Pizza?", "options": [{"text": "yes"}, {"text": "no"}]}}, "[poll] Pizza? / yes / no"),
    ],
)
def test_a_contact_a_place_and_a_poll_come_as_words_without_a_phone_number(
    harness: Harness, content: Json, text: str
) -> None:
    sends(harness, **content)
    assert [message["text"] for message in kept(harness)] == [text]
    assert "9123 4567" not in harness.stored() and "91234567" not in harness.stored()


def test_an_edit_can_bring_another_picture_with_the_same_words(harness: Harness) -> None:
    body = sends(harness, photo=[LARGE])
    harness.wait(5)
    [card] = harness.cards("Owen")
    other = {**LARGE, "file_id": "other", "file_unique_id": "o"}
    harness.push("edited_business_message", {**body, "photo": [other]})
    harness.settle()
    assert kept(harness)[0]["file"]["id"] == "other" and "large" not in harness.stored()
    harness.wait(5)
    assert harness.cards("Owen") not in ([], [card]) and harness.events("message_edited")  # The old draft is over.


def test_the_same_picture_with_a_new_number_is_no_edit(harness: Harness) -> None:
    body = sends(harness, photo=[LARGE])
    harness.push("edited_business_message", {**body, "photo": [{**LARGE, "file_id": "again"}]})
    harness.settle()
    assert kept(harness)[0]["file"]["id"] == "large" and not harness.events("message_edited")


def test_a_message_itself_says_only_that_there_was_a_photo_or_a_file(harness: Harness) -> None:
    """What is in it stands beside the messages. The number at Telegram goes to nobody."""
    sends(harness, MIRA, photo=[SMALL, LARGE], caption="look")
    sends(harness, MIRA, document=PDF)
    harness.wait(5)
    [request] = harness.claude.requests
    assert [message["text"] for message in request.data["messages"]] == ["[photo] look", "[file]"]
    assert {key for message in request.data["messages"] for key in message} == {"number", "by", "at", "text", "file"}
    assert {each.get("name") for each in request.data["attachments"]} == {None, "homework.pdf"}
    for word in ("large", "doc"):
        assert word not in str(request.data)
