"""Messages were edited or deleted, so what the memory has from them must go. A side session gets each file that names one of
them, and gives back its whole new text. This program writes it.

What Claude says decides only about the entries that name one of the messages. If it changed another one, its answer doesn't
count, and an entry that still names a deleted message is taken out by this program. If Claude can't do it at all, the bot asks for `by_program`, and all such entries go. So it always ends.

No trace has any of it, because the old words are in the prompt.
"""

from pathlib import Path
from typing import Any

from raven_agent.jobs import Job
from raven_agent.prompt import as_data, text_of
from raven_agent.side_sessions.learn import has_all
from raven_agent.side_sessions.session import SideSessions
from raven_agent.storage.disk import read_chat
from raven_agent.storage.memory import MemoryFolder, cleaned, with_notes, without_notes
from raven_interface.events import End, Reason
from raven_interface.sources import names, without
from raven_interface.work import Correct

Json = dict[str, Any]
MOST_TRIES = 5  # If the conversation writes in the same file meanwhile.

RULES = text_of("side/correct.md")

FORM: Json = {
    "type": "object",
    "properties": {"text": {"type": "string"}},
    "required": ["text"],
    "additionalProperties": False,
}


async def correct(side: SideSessions, memory: MemoryFolder, chats: Path, job: Job) -> End:
    """The handler for `Correct`."""
    work = job.work
    assert isinstance(work, Correct)
    memory.never_again(work.deleted)  # First, so that nothing brings them back from now on.
    corrected = list[int | None]()
    if work.is_gone and memory.forget_person(work.chat):
        corrected.append(work.chat)
    numbers, cost, why = {*work.edited, *work.deleted}, 0.0, None
    if job.starts > 1:  # Nobody knows which files it has corrected before the stop.
        corrected.append(None)
    for file in memory.naming(numbers):
        corrected.append(file.chat)
        for _ in range(MOST_TRIES):
            old = memory.text(file.name)
            if not names(old, numbers):
                break
            if work.by_program:
                new = cleaned(old, numbers)
            else:
                shown, notes = without_notes(old)  # The owner's notes. Claude doesn't see them, as in `learn.py`.
                asked = {
                    "file": shown,
                    "deleted": work.deleted,
                    "edited": _new_words(chats, work),
                }
                result = await side.run(RULES, [as_data(asked)], form=FORM)
                cost += result.end.cost
                if result.answer is None:
                    why = result.end.why
                    break
                new = without(result.answer["text"], work.deleted)
                if not has_all(without(shown, numbers), new, []):  # One bad answer must not cost a memory.
                    why = Reason.FAILED
                    break
                new = with_notes(new, [each for each in notes if not names(each, numbers)])
            if memory.rewrite(file.name, old, new):
                break
        else:
            why = Reason.FAILED
    return End(why=why, cost=cost, corrected=corrected)


def _new_words(chats: Path, work: Correct) -> list[Json]:
    try:
        lines = read_chat(chats, work.chat)
    except FileNotFoundError:
        lines = []
    there = {each["number"]: each for each in lines if "number" in each}
    return [there.get(number, {"number": number}) for number in work.edited]
