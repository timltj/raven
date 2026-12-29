"""Attachments on their way to the agent: a person or the owner sends one, and Claude can see it, or the owner hears why not."""

import json
from typing import Any

import pytest

from raven.agent.attachments import AGAIN, MOST_NEW
from raven.chats.attachment_errors import WHY
from raven.core.events import NotOpened
from raven.telegram.api import TelegramNotReachedError
from tests.raven.fake_sdk import Uses, asks
from tests.raven.harness import MIRA, Harness
from tests.raven.sample_files import photo, small_jpeg, zipped

Json = dict[str, Any]
LAKE = photo("LAKE")
TOKEN = "12:MADE-UP"


def there(harness: Harness, number: int, chat: int = MIRA) -> Json | None:
    """What the agent has of an attachment."""
    found = harness.agent.attachments.find(chat, number)
    return found.about if found else None


def puts(harness: Harness) -> list[tuple[str, str]]:
    return [each for each in harness.agent.calls if each[0] == "PUT" and each[1].startswith("/files/")]


def looks(chat: int, number: int) -> list[Any]:
    """Claude calls `get_file` for this message."""
    return [Uses("get_file", lambda: {"chat": chat, "number": number}), "I looked."]


def seen(harness: Harness, chat: int, number: int, text: str = "what is it?") -> Json:
    """The owner asks, and Claude looks at this one. Returns what it got."""
    harness.agent.sdk.will(looks(chat, number))
    harness.types(text)
    harness.agent_goes_on()
    harness.settle()
    found: Json = json.loads(harness.agent.sdk.heard[-1])
    return found


def test_an_attachment_is_open_when_it_arrives_without_a_word_of_the_owner(harness: Harness) -> None:
    number = harness.sends_file(MIRA, LAKE)["message_id"]
    harness.settle()
    about = there(harness, number)
    assert about and about["kind"] == "image"
    assert (harness.agent.folder / f"files/{MIRA}/{number}/1.png").read_bytes() == LAKE
    assert harness.agent.sdk.prompts == [] and harness.events("file_opened")
    before = len(harness.telegram.downloads)
    assert seen(harness, MIRA, number) == about
    assert harness.telegram.downloads[before:] == []  # It was there already.


def test_after_a_restart_of_the_bot_nothing_is_downloaded_again(harness: Harness) -> None:
    harness.sends_file(MIRA, LAKE)
    harness.settle()
    calls = puts(harness)
    harness.start()
    harness.settle()
    assert puts(harness) == calls


def test_a_file_is_no_answer_to_a_question(harness: Harness) -> None:
    harness.agent.sdk.will(asks(("Which Ben?", ["From work", "Your cousin"])))
    harness.types("tell ben i'm late")
    harness.gives_file(LAKE, caption="this one")
    assert harness.agent.sdk.permissions == [] and "From work" in harness.labels()
    harness.tap("From work")
    harness.agent_goes_on()
    harness.settle()
    assert len(harness.agent.sdk.prompts) == 2 and harness.agent.sdk.prompts[1].endswith("this one")


def test_what_the_owner_sends_to_the_bot_can_be_seen_and_goes_with_the_conversation(harness: Harness) -> None:
    number = harness.gives_file(LAKE, caption="where is this?")
    assert harness.agent.sdk.prompts[-1].endswith(f"get_file with chat 0 and number {number}.]\nwhere is this?")
    assert seen(harness, 0, number)["kind"] == "image"
    harness.types("/clear")
    assert there(harness, number, chat=0) is None
    assert str(number) not in (harness.data / "agent/files.json").read_text()


def test_the_photos_of_an_album_are_one_question(harness: Harness) -> None:
    first = harness.gives_file(LAKE, caption="which one?", media_group_id="g1")
    second = harness.gives_file(LAKE, media_group_id="g1")
    assert harness.agent.sdk.prompts == []
    harness.wait(3)
    [prompt] = harness.agent.sdk.prompts
    assert f"number {first}." in prompt and f"number {second}." in prompt and prompt.endswith("which one?")


def test_a_forwarded_file_is_taken_but_not_its_words(harness: Harness) -> None:
    harness.gives_file(LAKE, caption="FOREIGN-WORDS", forward_origin={"type": "user"})
    [asked] = harness.agent.sdk.prompts
    assert "get_file" in str(asked) and "FOREIGN-WORDS" not in f"{asked}{harness.stored()}"


@pytest.mark.parametrize(
    ("content", "why"),
    [
        (b"PK\x03\x04 broken", NotOpened.DAMAGED),
        (TelegramNotReachedError("made up"), NotOpened.NO_ANSWER),
    ],
)
def test_the_reason_comes_from_the_app(harness: Harness, content: bytes | BaseException, why: NotOpened) -> None:
    number = harness.sends_file(MIRA, content, "a.zip")["message_id"]
    harness.settle()
    assert (there(harness, number) or {})["problem"] == WHY[why]
    seen(harness, MIRA, number)
    assert harness.told[-1].startswith("I looked.\n\nI couldn't open a file in Mira's chat: " + WHY[why])
    assert any(f"why={why.value}" in line for line in harness.events("file_not_opened"))


def test_of_one_that_is_too_large_only_the_preview_comes(harness: Harness) -> None:
    body = harness.sends(MIRA, **harness.attachment("video", b"x", preview=small_jpeg(), file_size=30 << 20))
    harness.settle()
    about = there(harness, body["message_id"])
    assert about and about["kind"] == "image" and WHY[NotOpened.TOO_LARGE] in about["note"]
    assert harness.telegram.downloads[-1] != body["video"]["file_id"]


def test_a_voice_message_is_never_downloaded(harness: Harness) -> None:
    body = harness.sends(MIRA, **harness.attachment("voice", b"x", duration=42))
    harness.settle()
    assert (there(harness, body["message_id"]) or {})["problem"] == WHY[NotOpened.ONLY_SOUND]
    assert harness.telegram.downloads == []


def test_a_message_that_has_no_attachment_gets_an_answer_too(harness: Harness) -> None:
    number = harness.writes(MIRA, "hi")["message_id"]
    harness.settle()
    assert seen(harness, MIRA, number)["problem"] == WHY[NotOpened.GONE]
    assert there(harness, number) is None


def test_a_deleted_message_and_a_deleted_chat_take_theirs_along(harness: Harness) -> None:
    hi = harness.writes(MIRA, "hi")
    one, two = (harness.sends_file(MIRA, LAKE) for _ in range(2))
    harness.settle()
    harness.deletes(one)
    harness.settle()
    assert there(harness, one["message_id"]) is None and there(harness, two["message_id"])
    harness.agent.stop()  # It hears of it later.
    harness.deletes(hi, two)
    harness.settle()
    harness.agent.start()
    harness.wait(AGAIN)
    assert [*(harness.agent.folder / "files").iterdir()] == []


def test_an_edit_that_brings_another_one_takes_the_old_one_away(harness: Harness) -> None:
    body = harness.sends_file(MIRA, b"MADE-UP first", "a.txt")
    harness.settle()
    harness.push("edited_business_message", {**body, **harness.file(b"MADE-UP second", "a.txt")})
    harness.settle()
    path = harness.agent.folder / f"files/{MIRA}/{body['message_id']}/1.txt"
    assert path.read_text() == "MADE-UP second"


def test_one_that_leaves_the_history_goes(harness: Harness) -> None:
    harness.settings |= {"MESSAGES_KEPT": "20"}
    harness.start()
    number = harness.sends_file(MIRA, LAKE)["message_id"]
    harness.settle()
    assert there(harness, number)
    for _ in range(20):
        harness.writes(MIRA, "hi")
    harness.settle()
    assert there(harness, number) is None


def test_of_many_only_the_latest_open_by_themselves(harness: Harness) -> None:
    numbers = [harness.sends_file(MIRA, b"MADE-UP", "a.txt")["message_id"] for _ in range(MOST_NEW + 2)]
    harness.settle()
    assert [bool(there(harness, number)) for number in numbers] == [False] * 2 + [True] * MOST_NEW
    assert seen(harness, MIRA, numbers[0])["kind"] == "text"


def test_without_the_agent_nothing_is_downloaded_and_it_comes_later(harness: Harness) -> None:
    harness.agent.stop()
    number = harness.sends_file(MIRA, LAKE)["message_id"]
    harness.settle()
    harness.wait(AGAIN)
    assert harness.telegram.downloads == []
    harness.agent.start()
    harness.wait(AGAIN)
    assert there(harness, number)


def test_one_that_ends_the_agent_each_time_is_left_alone(harness: Harness, monkeypatch: pytest.MonkeyPatch) -> None:
    async def breaks(*_: Any, **__: Any) -> None:
        raise MemoryError

    with monkeypatch.context() as patch:
        patch.setattr(harness.agent.attachments, "give", breaks)
        harness.sends_file(MIRA, LAKE)
        harness.settle()
        for _ in range(5):
            harness.wait(AGAIN)
    assert len(puts(harness)) == 2
    number = harness.sends_file(MIRA, zipped({"a.txt": b"MADE-UP"}), "a.zip")["message_id"]
    harness.settle()
    assert there(harness, number)


def test_the_agent_never_gets_a_number_or_an_address_of_telegram(harness: Harness) -> None:
    body = harness.sends_file(MIRA, LAKE, "a.png", caption="look")
    harness.gives_file(LAKE, caption="and this?")
    harness.settle()
    files = [each for each in harness.agent.folder.rglob("*") if each.is_file()]
    everything = b"".join(each.read_bytes() for each in files) + "".join(harness.agent.sdk.prompts).encode()
    assert body["document"]["file_id"].encode() not in everything and TOKEN.encode() not in everything
    assert b"api.telegram.org" not in everything and LAKE in everything
