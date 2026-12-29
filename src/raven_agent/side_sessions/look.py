"""The look at stickers: a side session gets their pictures and emojis, and says in a few words what is on each one. It knows
no chat and no person. What it says is still a stranger's text, because a picture can say anything: the bot makes it short
and stores it, and later it is only data."""

from pathlib import Path
from typing import Any

from raven_agent.jobs import Job
from raven_agent.prompt import text_of
from raven_agent.side_sessions.session import PICTURES, File, SideSessions
from raven_agent.storage.attachments import Attachments
from raven_interface.attachments import STICKERS
from raven_interface.events import End, Reason
from raven_interface.work import LookAtStickers

MOST_PICTURES = 100  # In a prompt. The API takes no more, and one that moves has many.

RULES = text_of("side/look.md")

FORM: dict[str, Any] = {
    "type": "object",
    "properties": {
        "stickers": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {"number": {"type": "integer"}, "shows": {"type": "string"}},
                "required": ["number", "shows"],
                "additionalProperties": False,
            },
        }
    },
    "required": ["stickers"],
    "additionalProperties": False,
}


async def look_at(side: SideSessions, attachments: Attachments, job: Job) -> End:
    """The handler for `LookAtStickers`."""
    work = job.work
    assert isinstance(work, LookAtStickers)
    prompt = list[str | File]()
    for number, emoji in work.emojis.items():
        if pictures := _pictures(attachments, number, max(1, MOST_PICTURES // len(work.emojis))):
            prompt += [f"Sticker {number}, {emoji}", *pictures]
    if not prompt:  # The bot gives them again.
        return End(why=Reason.FAILED)
    result = await side.run(RULES, prompt, form=FORM)
    if result.answer is None:
        return result.end
    shows = {each["number"]: each["shows"] for each in result.answer["stickers"] if each["number"] in work.emojis}
    return result.end.model_copy(update={"shows": shows})


def _pictures(attachments: Attachments, number: int, most: int) -> list[File]:
    """Only pictures, whatever Telegram gave in place of a sticker."""
    found = attachments.find(STICKERS, number)
    about = found.about if found else {}
    paths = [Path(each["path"]) for each in ([about] if "path" in about else about.get("paths", []))]
    paths = [each for each in paths if each.suffix in PICTURES]
    every = -(-len(paths) // most) or 1  # Of many moments, some from the whole length.
    return [File(each.name, each.read_bytes()) for each in paths[::every]]
