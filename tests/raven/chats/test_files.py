"""What is kept of a photo or a file in a chat: its number at Telegram, its kind and its name, and never the content."""

import json
from typing import Any

import pytest

from tests.raven.world import MIRA, OWEN, World

Json = dict[str, Any]
SMALL = {"file_id": "small", "file_unique_id": "s", "width": 90, "height": 60, "file_size": 900}
LARGE = {"file_id": "large", "file_unique_id": "l", "width": 1280, "height": 960, "file_size": 90_000}
PDF = {"file_id": "doc", "file_unique_id": "d", "file_name": "homework.pdf", "file_size": 5000}


def sends(world: World, person: int = OWEN, **content: Any) -> Json:
    body = world.message(person, person, **content)
    world.push("business_message", body)
    world.settle()
    return body


def kept(world: World, person: int = OWEN) -> list[Json]:
    path = world.data / f"chats/{person}/history.jsonl"
    return [json.loads(line) for line in path.read_text().splitlines()]


def test_a_photo_is_kept_as_the_number_of_its_largest_picture(world: World) -> None:
    sends(world, photo=[SMALL, LARGE], caption="homework")
    [message] = kept(world)
    assert message["text"] == "[photo] homework"
    assert message["file"] == {"id": "large", "same": "l", "kind": "photo", "size": 90_000}


def test_a_file_is_kept_with_its_name_without_private_details(world: World) -> None:
    sends(world, document={**PDF, "file_name": "Owen Fakename +47 9123 4567.pdf"})
    [message] = kept(world)
    assert message["text"] == "[file]"
    assert message["file"] == {
        "id": "doc",
        "same": "d",
        "kind": "file",
        "name": "Owen [surname removed] [number removed].pdf",
        "size": 5000,
    }


def test_a_long_name_is_cut_and_a_missing_one_is_none(world: World) -> None:
    sends(world, document={**PDF, "file_name": "x" * 5000})
    sends(world, document={"file_id": "doc", "file_unique_id": "d"})
    first, second = kept(world)
    assert len(first["file"]["name"]) == 100 and "name" not in second["file"]


def test_a_file_above_the_limit_of_telegram_is_marked(world: World) -> None:
    sends(world, document={**PDF, "file_size": 20 * 1024 * 1024 + 1})
    assert kept(world)[0]["file"]["too_large"] is True


ITS = {"file_id": "x", "file_unique_id": "y", "file_size": 3000, "thumbnail": {"file_id": "small"}}


@pytest.mark.parametrize(
    ("content", "text", "file"),
    [
        ({"video": {**ITS, "duration": 75}}, "[video]", {"kind": "video", "seconds": 75, "preview": "small"}),
        ({"video_note": {**ITS, "duration": 9}}, "[video message]", {"kind": "video_message", "seconds": 9}),
        ({"voice": {**ITS, "duration": 42}}, "[voice message]", {"kind": "voice_message", "seconds": 42}),
        # Telegram also gives a GIF as a file.
        ({"animation": {**ITS, "duration": 3}, "document": ITS}, "[GIF]", {"kind": "gif", "seconds": 3}),
        ({"sticker": {**ITS, "emoji": "\U0001f44d"}}, "[sticker \U0001f44d]", {"kind": "sticker"}),
        ({"sticker": {**ITS, "is_video": True}}, "[sticker ]", {"kind": "video_sticker"}),
        ({"sticker": {**ITS, "is_animated": True}}, "[sticker ]", {"kind": "animated_sticker"}),
        (
            {"audio": {**ITS, "duration": 200, "title": "Hills", "performer": "Fakename Four"}},
            "[audio]",
            {"kind": "song", "title": "Hills", "artist": "[surname removed] Four", "seconds": 200},
        ),
    ],
)
def test_the_length_the_size_and_the_preview_of_each_kind_are_kept(
    world: World, content: Json, text: str, file: Json
) -> None:
    sends(world, **content)
    [message] = kept(world)
    assert message["text"] == text
    assert message["file"] == {"id": "x", "same": "y", "size": 3000, "preview": "small", **file}


@pytest.mark.parametrize("wrong", [-5, "42", 10**30, None])
def test_a_wrong_size_or_length_counts_as_unknown(world: World, wrong: object) -> None:
    sends(world, video={**ITS, "duration": wrong, "file_size": wrong})
    assert kept(world)[0]["file"].keys() == {"id", "same", "kind", "preview"}


@pytest.mark.parametrize(
    ("content", "text"),
    [
        (
            {"contact": {"phone_number": "+47 9123 4567", "first_name": "Ada", "last_name": "Pretend"}},
            "[contact] Ada",
        ),
        ({"location": {"latitude": 59.9139, "longitude": 10.7522}}, "[location]"),
        (
            {"venue": {"title": "Cafe Made-Up", "address": "Long Road 1"}, "location": {"latitude": 1, "longitude": 1}},
            "[location] Cafe Made-Up, Long Road 1",
        ),
        ({"poll": {"question": "Pizza?", "options": [{"text": "yes"}, {"text": "no"}]}}, "[poll] Pizza? / yes / no"),
    ],
)
def test_a_contact_a_place_and_a_poll_come_as_words_without_a_phone_number(
    world: World, content: Json, text: str
) -> None:
    sends(world, **content)
    assert [message["text"] for message in kept(world)] == [text] and "9123" not in world.stored()


def test_an_edit_can_bring_another_picture_with_the_same_words(world: World) -> None:
    body = sends(world, photo=[LARGE])
    world.wait(5)
    [card] = world.cards("Owen")
    other = {**LARGE, "file_id": "other", "file_unique_id": "o"}
    world.push("edited_business_message", {**body, "photo": [other]})
    world.settle()
    assert kept(world)[0]["file"]["id"] == "other" and "large" not in world.stored()
    world.wait(5)
    assert world.cards("Owen") not in ([], [card]) and world.events("message_edited")  # The old draft is over.


def test_the_same_picture_with_a_new_number_is_no_edit(world: World) -> None:
    body = sends(world, photo=[LARGE])
    world.push("edited_business_message", {**body, "photo": [{**LARGE, "file_id": "again"}]})
    world.settle()
    assert kept(world)[0]["file"]["id"] == "large" and not world.events("message_edited")


def test_a_deletion_takes_the_number_too(world: World) -> None:
    sends(world, text="hi")
    world.deletes(sends(world, document=PDF))
    world.settle()
    assert "homework.pdf" not in world.stored() and "doc" not in str(kept(world))


def test_a_message_itself_says_only_that_there_was_a_photo_or_a_file(world: World) -> None:
    """What is in it stands beside the messages. The number at Telegram goes to nobody."""
    sends(world, MIRA, photo=[SMALL, LARGE], caption="look")
    sends(world, MIRA, document=PDF)
    world.wait(5)
    [request] = world.claude.requests
    assert [message["text"] for message in request.data["messages"]] == ["[photo] look", "[file]"]
    assert {key for message in request.data["messages"] for key in message} == {"number", "by", "at", "text", "file"}
    assert {each.get("name") for each in request.data["attachments"]} == {None, "homework.pdf"}
    for word in ("large", "doc"):
        assert word not in str(request.data)
