"""Attachments on their way to the agent: a person or the owner sends one, and Claude can see it, or the owner hears why not."""

import json
from typing import Any

import pytest

from raven.agent.files import AGAIN, MOST_NEW
from raven.chats.attachments import WHY
from raven.core.events import NotOpened
from raven.telegram.api import TelegramNotReached
from tests.raven.fake_sdk import Uses, asks
from tests.raven.made_up_files import photo, small_jpeg, zipped
from tests.raven.world import MIRA, World

Json = dict[str, Any]
LAKE = photo("LAKE")
TOKEN = "12:MADE-UP"


def there(world: World, number: int, chat: int = MIRA) -> Json | None:
    """What the agent has of an attachment."""
    found = world.agent.attachments.find(chat, number)
    return found.about if found else None


def puts(world: World) -> list[tuple[str, str]]:
    return [each for each in world.agent.calls if each[0] == "PUT" and each[1].startswith("/files/")]


def looks(chat: int, number: int) -> list[Any]:
    """Claude calls `get_file` for this message."""
    return [Uses("get_file", lambda: {"chat": chat, "number": number}), "I looked."]


def seen(world: World, chat: int, number: int, text: str = "what is it?") -> Json:
    """The owner asks, and Claude looks at this one. Returns what it got."""
    world.agent.sdk.will(looks(chat, number))
    world.types(text)
    world.agent_goes_on()
    world.settle()
    found: Json = json.loads(world.agent.sdk.heard[-1])
    return found


def test_an_attachment_is_open_when_it_arrives_without_a_word_of_the_owner(world: World) -> None:
    number = world.sends_file(MIRA, LAKE)["message_id"]
    world.settle()
    about = there(world, number)
    assert about and about["kind"] == "image"
    assert (world.agent.folder / f"files/{MIRA}/{number}/1.png").read_bytes() == LAKE
    assert world.agent.sdk.prompts == [] and world.events("file_opened")
    before = len(world.telegram.downloads)
    assert seen(world, MIRA, number) == about
    assert world.telegram.downloads[before:] == []  # It was there already.


def test_after_a_restart_of_the_bot_nothing_is_downloaded_again(world: World) -> None:
    world.sends_file(MIRA, LAKE)
    world.settle()
    calls = puts(world)
    world.start()
    world.settle()
    assert puts(world) == calls


def test_one_from_before_the_agent_comes_when_claude_asks_for_it(world: World) -> None:
    number = world.sends_file(MIRA, LAKE)["message_id"]
    world.settle()
    world.wait(60)
    world.new_agent()
    (world.data / "agent/files.json").unlink()
    world.start()
    world.settle()
    assert there(world, number) is None
    assert seen(world, MIRA, number)["kind"] == "image"
    assert world.told[-1] == "I looked."


def test_a_file_that_claude_waits_for_comes_once_also_after_a_restart_of_the_bot(world: World) -> None:
    numbers = [world.sends_file(MIRA, b"MADE-UP", "a.txt")["message_id"] for _ in range(MOST_NEW + 1)]
    world.settle()
    before = len(world.telegram.downloads)
    world.agent.hold()
    world.agent.sdk.will(looks(MIRA, numbers[0]))
    world.types("what is it?")
    assert json.loads(world.agent.sdk.heard[-1])["kind"] == "text"
    world.start()
    world.settle()
    world.agent_goes_on()
    world.settle()
    assert world.told[-1] == "I looked." and len(world.telegram.downloads) == before + 1


def test_a_file_is_no_answer_to_a_question(world: World) -> None:
    world.agent.sdk.will(asks(("Which Ben?", ["From work", "Your cousin"])))
    world.types("tell ben i'm late")
    world.gives_file(LAKE, caption="this one")
    assert world.agent.sdk.permissions == [] and "From work" in world.labels()
    world.tap("From work")
    world.agent_goes_on()
    world.settle()
    assert len(world.agent.sdk.prompts) == 2 and world.agent.sdk.prompts[1].endswith("this one")


def test_what_the_owner_sends_to_the_bot_can_be_seen_and_goes_with_the_conversation(world: World) -> None:
    number = world.gives_file(LAKE, caption="where is this?")
    assert world.agent.sdk.prompts[-1].endswith(f"get_file with chat 0 and number {number}.]\nwhere is this?")
    assert seen(world, 0, number)["kind"] == "image"
    world.types("/clear")
    assert there(world, number, chat=0) is None
    assert str(number) not in (world.data / "agent/files.json").read_text()


def test_the_photos_of_an_album_are_one_question(world: World) -> None:
    first = world.gives_file(LAKE, caption="which one?", media_group_id="g1")
    second = world.gives_file(LAKE, media_group_id="g1")
    assert world.agent.sdk.prompts == []
    world.wait(3)
    [prompt] = world.agent.sdk.prompts
    assert f"number {first}." in prompt and f"number {second}." in prompt and prompt.endswith("which one?")


def test_a_forwarded_file_is_taken_but_not_its_words(world: World) -> None:
    world.gives_file(LAKE, caption="FOREIGN-WORDS", forward_origin={"type": "user"})
    [asked] = world.agent.sdk.prompts
    assert "get_file" in str(asked) and "FOREIGN-WORDS" not in f"{asked}{world.stored()}"


@pytest.mark.parametrize(
    ("content", "why"),
    [
        (b"PK\x03\x04 broken", NotOpened.DAMAGED),
        (b"\0\1", NotOpened.OTHER_KIND),
        (TelegramNotReached("made up"), NotOpened.NO_ANSWER),
    ],
)
def test_the_reason_comes_from_the_app(world: World, content: bytes | BaseException, why: NotOpened) -> None:
    number = world.sends_file(MIRA, content, "a.zip")["message_id"]
    world.settle()
    assert (there(world, number) or {})["problem"] == WHY[why]
    seen(world, MIRA, number)
    assert world.told[-1].startswith("I looked.\n\nI couldn't open a file in Mira's chat: " + WHY[why])
    assert any(f"why={why.value}" in line for line in world.events("file_not_opened"))


def test_of_one_that_is_too_large_only_the_preview_comes(world: World) -> None:
    body = world.sends(MIRA, **world.attachment("video", b"x", preview=small_jpeg(), file_size=30 << 20))
    world.settle()
    about = there(world, body["message_id"])
    assert about and about["kind"] == "image" and WHY[NotOpened.TOO_LARGE] in about["note"]
    assert world.telegram.downloads[-1] != body["video"]["file_id"]


def test_a_voice_message_is_never_downloaded(world: World) -> None:
    body = world.sends(MIRA, **world.attachment("voice", b"x", duration=42))
    world.settle()
    assert (there(world, body["message_id"]) or {})["problem"] == WHY[NotOpened.ONLY_SOUND]
    assert world.telegram.downloads == []


def test_a_message_that_has_no_attachment_gets_an_answer_too(world: World) -> None:
    number = world.writes(MIRA, "hi")["message_id"]
    world.settle()
    assert seen(world, MIRA, number)["problem"] == WHY[NotOpened.GONE]
    assert there(world, number) is None


def test_a_deleted_message_and_a_deleted_chat_take_theirs_along(world: World) -> None:
    hi = world.writes(MIRA, "hi")
    one, two = (world.sends_file(MIRA, LAKE) for _ in range(2))
    world.settle()
    world.deletes(one)
    world.settle()
    assert there(world, one["message_id"]) is None and there(world, two["message_id"])
    world.agent.stop()  # It hears of it later.
    world.deletes(hi, two)
    world.settle()
    world.agent.start()
    world.wait(AGAIN)
    assert [*(world.agent.folder / "files").iterdir()] == []


def test_an_edit_that_brings_another_one_takes_the_old_one_away(world: World) -> None:
    body = world.sends_file(MIRA, b"MADE-UP first", "a.txt")
    world.settle()
    world.push("edited_business_message", {**body, **world.file(b"MADE-UP second", "a.txt")})
    world.settle()
    path = world.agent.folder / f"files/{MIRA}/{body['message_id']}/1.txt"
    assert path.read_text() == "MADE-UP second"


def test_one_that_leaves_the_history_goes(world: World) -> None:
    world.settings |= {"MESSAGES_KEPT": "20"}
    world.start()
    number = world.sends_file(MIRA, LAKE)["message_id"]
    world.settle()
    assert there(world, number)
    for _ in range(20):
        world.writes(MIRA, "hi")
    world.settle()
    assert there(world, number) is None


def test_of_many_only_the_latest_open_by_themselves(world: World) -> None:
    numbers = [world.sends_file(MIRA, b"MADE-UP", "a.txt")["message_id"] for _ in range(MOST_NEW + 2)]
    world.settle()
    assert [bool(there(world, number)) for number in numbers] == [False] * 2 + [True] * MOST_NEW
    assert seen(world, MIRA, numbers[0])["kind"] == "text"


def test_without_the_agent_nothing_is_downloaded_and_it_comes_later(world: World) -> None:
    world.agent.stop()
    number = world.sends_file(MIRA, LAKE)["message_id"]
    world.settle()
    world.wait(AGAIN)
    assert world.telegram.downloads == []
    world.agent.start()
    world.wait(AGAIN)
    assert there(world, number)


def test_one_that_ends_the_agent_each_time_is_left_alone(world: World, monkeypatch: pytest.MonkeyPatch) -> None:
    async def breaks(*_: Any, **__: Any) -> None:
        raise MemoryError

    with monkeypatch.context() as patch:
        patch.setattr(world.agent.attachments, "give", breaks)
        world.sends_file(MIRA, LAKE)
        world.settle()
        for _ in range(5):
            world.wait(AGAIN)
    assert len(puts(world)) == 2
    number = world.sends_file(MIRA, zipped({"a.txt": b"MADE-UP"}), "a.zip")["message_id"]
    world.settle()
    assert there(world, number)


def test_the_agent_never_gets_a_number_or_an_address_of_telegram(world: World) -> None:
    body = world.sends_file(MIRA, LAKE, "a.png", caption="look")
    world.gives_file(LAKE, caption="and this?")
    world.settle()
    files = [each for each in world.agent.folder.rglob("*") if each.is_file()]
    everything = b"".join(each.read_bytes() for each in files) + "".join(world.agent.sdk.prompts).encode()
    assert body["document"]["file_id"].encode() not in everything and TOKEN.encode() not in everything
    assert b"api.telegram.org" not in everything and LAKE in everything


def test_a_repeated_stream_brings_the_reason_once(world: World) -> None:
    """The bot stops in the middle of the answer, and hears all of it again."""
    number = world.sends_file(MIRA, b"\0\1", "a.bin")["message_id"]
    world.settle()
    world.agent.hold()
    world.agent.sdk.will(looks(MIRA, number))
    world.types("what is it?")
    world.start()
    world.settle()
    world.agent_goes_on()
    world.settle()
    assert world.told[-1].count("I couldn't open") == 1
