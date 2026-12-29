"""What the owner hears about an attachment that nobody can open. It doesn't rest on what Claude says about it."""

import pytest

from raven.chats.state import Message
from raven.core.clock import DAY
from raven.core.events import By
from raven.core.storage import write_lines
from raven.telegram.api import TelegramRejectedError
from tests.raven.agent.test_attachments import seen
from tests.raven.harness import OWEN, Harness

BEFORE = "it is from before I was connected, and Telegram gives me nothing older."
OLD = 1


def had(harness: Harness, text: str) -> None:
    """The chat has an old message from before Raven started, with only its label in the text."""
    harness.owner_writes(OWEN, "hi")
    harness.settle()
    old = Message(id=OLD, at=int(harness.now - 2 * DAY), by=By.PERSON, text=text)
    path = harness.data / f"chats/{OWEN}/history.jsonl"
    now = [Message.model_validate_json(line) for line in path.read_text().splitlines()]
    write_lines(path, [old, *now])
    harness.start()
    harness.settle()


@pytest.mark.parametrize(
    ("label", "called"),
    [
        ("[video message]", "a video message"),
        ("[photo] look at this", "a photo"),
    ],
)
def test_the_owner_hears_why_and_what_helps(harness: Harness, label: str, called: str) -> None:
    had(harness, label)
    assert seen(harness, OWEN, OLD)["problem"] == BEFORE
    assert "not_exported" in harness.events("file_not_opened")[-1]
    assert harness.told[-1] == (
        f"I looked.\n\nI couldn't open {called} in Owen's chat: {BEFORE} Forward it to me here, and I'll look at it."
    )


def test_a_sticker_sent_to_the_bot_only_brings_its_pack_so_a_screenshot_helps(harness: Harness) -> None:
    had(harness, "[sticker 🐶]")
    seen(harness, OWEN, OLD)
    assert harness.told[-1].endswith(f"{BEFORE} Send me a screenshot of it, and I'll look at that.")


@pytest.mark.parametrize("text", ["[location]", "[photo"])
def test_what_is_no_attachment_stays_a_text(harness: Harness, text: str) -> None:
    had(harness, text)
    history = (harness.data / f"history/{OWEN}.jsonl").read_text()
    assert text in history and '"file"' not in history


def test_a_label_that_someone_types_today_is_only_a_text(harness: Harness) -> None:
    harness.writes(OWEN, "[photo] of my cat")
    harness.settle()
    history = (harness.data / f"history/{OWEN}.jsonl").read_text()
    assert "[photo] of my cat" in history and '"file"' not in history


@pytest.mark.parametrize(
    ("content", "helps"),
    [
        (b"x" * (20 * 1024 * 1024 + 1), "Send me a smaller copy, and I'll look at it."),
        (TelegramRejectedError(400), "If you still have it, send it to me here."),
        (b"abc\x00def", "A screenshot or a PDF of it would work."),
    ],
)
def test_each_reason_says_what_helps(harness: Harness, content: bytes | BaseException, helps: str) -> None:
    number = harness.sends_file(OWEN, content, "a.bin")["message_id"]
    harness.settle()
    seen(harness, OWEN, number)
    assert harness.told[-1].endswith(helps)


def test_content_that_is_no_attachment_gets_a_clear_message(harness: Harness) -> None:
    harness.push_to_bot(location={"latitude": 1.0, "longitude": 1.0})
    harness.push_to_bot(**harness.attachment("voice", b"x", duration=42))
    harness.settle()
    assert harness.told[-1] == "I can't use this\nI can't listen to voice messages. Yours is 0:42 long."
    assert harness.agent.sdk.prompts == []
