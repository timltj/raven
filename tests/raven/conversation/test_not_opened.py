"""What the owner hears about an attachment that nobody can open. It doesn't rest on what Claude says about it."""

import pytest

from raven.chats.state import Message
from raven.core.clock import DAY
from raven.core.events import By
from raven.core.files import write_lines
from raven.telegram.api import TelegramRejected
from tests.raven.agent.test_files import seen
from tests.raven.world import OWEN, World

BEFORE = "it is from before I was connected, and Telegram gives me nothing older."
OLD = 1


def had(world: World, text: str) -> None:
    """The chat has an old message from before Raven started, with only its label in the text."""
    world.owner_writes(OWEN, "hi")
    world.settle()
    old = Message(id=OLD, at=int(world.now - 2 * DAY), by=By.PERSON, text=text)
    path = world.data / f"chats/{OWEN}/history.jsonl"
    now = [Message.model_validate_json(line) for line in path.read_text().splitlines()]
    write_lines(path, [old, *now])
    world.start()
    world.settle()


@pytest.mark.parametrize(
    ("label", "called"),
    [
        ("[video message]", "a video message"),
        ("[photo] look at this", "a photo"),
    ],
)
def test_the_owner_hears_why_and_what_helps(world: World, label: str, called: str) -> None:
    had(world, label)
    assert seen(world, OWEN, OLD)["problem"] == BEFORE
    assert "not_exported" in world.events("file_not_opened")[-1]
    assert world.told[-1] == (
        f"I looked.\n\nI couldn't open {called} in Owen's chat: {BEFORE} Forward it to me here, and I'll look at it."
    )


def test_a_sticker_sent_to_the_bot_only_brings_its_pack_so_a_screenshot_helps(world: World) -> None:
    had(world, "[sticker 🐶]")
    seen(world, OWEN, OLD)
    assert world.told[-1].endswith(f"{BEFORE} Send me a screenshot of it, and I'll look at that.")


@pytest.mark.parametrize("text", ["[location]", "[photo"])
def test_what_is_no_attachment_stays_a_text(world: World, text: str) -> None:
    had(world, text)
    history = (world.data / f"history/{OWEN}.jsonl").read_text()
    assert text in history and '"file"' not in history


def test_a_label_that_someone_types_today_is_only_a_text(world: World) -> None:
    world.writes(OWEN, "[photo] of my cat")
    world.settle()
    history = (world.data / f"history/{OWEN}.jsonl").read_text()
    assert "[photo] of my cat" in history and '"file"' not in history


@pytest.mark.parametrize(
    ("content", "helps"),
    [
        (b"x" * (20 * 1024 * 1024 + 1), "Send me a smaller copy, and I'll look at it."),
        (TelegramRejected(400), "If you still have it, send it to me here."),
        (b"abc\x00def", "A screenshot or a PDF of it would work."),
    ],
)
def test_each_reason_says_what_helps(world: World, content: bytes | BaseException, helps: str) -> None:
    number = world.sends_file(OWEN, content, "a.bin")["message_id"]
    world.settle()
    seen(world, OWEN, number)
    assert world.told[-1].endswith(helps)


def test_content_that_is_no_attachment_gets_a_clear_message(world: World) -> None:
    world.push_to_bot(location={"latitude": 1.0, "longitude": 1.0})
    world.push_to_bot(**world.attachment("voice", b"x", duration=42))
    world.settle()
    assert world.told[-1] == "I can't use this\nI can't listen to voice messages. Yours is 0:42 long."
    assert world.agent.sdk.prompts == []
