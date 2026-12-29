"""Learn once a day: a side session gets the memory of one person and the new messages of their chat, and gives back the
whole new text of their file. This program writes it, so what a stranger wrote can reach no other file.

One bad answer must not cost a memory. So the text counts only if each line of before is still in it, or if Claude says that
it changed or left out that line. It also doesn't count if the memory or the messages changed meanwhile. In each of these
cases, Claude does it again, with what is there now.
"""

from pathlib import Path
from typing import Any

from raven_agent.jobs import Job
from raven_agent.prompt import as_data, text_of
from raven_agent.side_sessions.session import SideSessions
from raven_agent.skills import as_text
from raven_agent.storage.disk import read_chat
from raven_agent.storage.memory import MemoryFolder, with_notes, without_notes
from raven_interface.events import End, Reason
from raven_interface.work import Learn

Json = dict[str, Any]
MOST_TRIES = 3  # In a day.
BEFORE = 20  # Messages from before the new ones, so that Claude knows what they are about.

RULES = text_of("side/learn.md").format(keeping_memory=as_text("keeping-memory"))

FORM: Json = {
    "type": "object",
    "properties": {"memory": {"type": "string"}, "gone": {"type": "array", "items": {"type": "string"}}},
    "required": ["memory", "gone"],
    "additionalProperties": False,
}


async def learn(side: SideSessions, memory: MemoryFolder, chats: Path, job: Job) -> End:
    """The handler for `Learn`."""
    work = job.work
    assert isinstance(work, Learn)
    cost, end = 0.0, End()
    for _ in range(MOST_TRIES):
        messages, old = _messages(chats, work), memory.of(work.chat)
        shown, notes = without_notes(old)
        if not any(each["number"] > work.since for each in messages):  # They were deleted since.
            return End(cost=cost)
        asked = {"person": work.name, "memory": shown, "learn_after": work.since, "messages": messages}
        result = await side.run(RULES, [as_data(asked)], form=FORM)
        cost += result.end.cost
        end = result.end.model_copy(update={"cost": cost})
        if result.answer is None:
            return end
        new, gone = result.answer["memory"], result.answer["gone"]
        if messages != _messages(chats, work) or not has_all(shown, new, gone):
            continue
        if new.strip() == shown.strip():
            if old:  # The index has no line yet, if a stop came right after the text was written.
                memory.replace(work.chat, old, old, work.name)
            return end
        if memory.replace(work.chat, old, with_notes(new, notes), work.name):
            return end.model_copy(update={"changed": True})
    return end.model_copy(update={"why": Reason.FAILED})


def has_all(old: str, new: str, gone: list[str]) -> bool:
    """If nothing of the old text is missing without a word about it. An empty text in place of a memory never counts."""
    if not new.strip():
        return not old.strip()
    return not _lines(old) - _lines(new) - _lines("\n".join(gone))


def _lines(text: str) -> set[str]:
    """Without what only makes it a list."""
    return {line.strip(" \t-*") for line in text.splitlines()} - {""}


def _messages(chats: Path, work: Learn) -> list[Json]:
    """The new ones, and some from before. A later one than `until` waits for the next day, or it would be learned twice.
    Empty if the chat is gone."""
    try:
        lines = read_chat(chats, work.chat)
    except FileNotFoundError:
        return []
    found = [each for each in lines if "number" in each and each["number"] <= work.until]
    new = [each for each in found if each["number"] > work.since]
    return [*found[: len(found) - len(new)][-BEFORE:], *new]
