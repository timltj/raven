"""The traces of what the agent does. The bot writes them: the agent has a shell, and so must not reach MLflow.

When a message is edited or deleted, all traces that can have its words are deleted (`agent/traces/deletion.py`). An answer can say
again what the conversation read days ago. So each of its traces names all chats that it has read since `/clear`, and this
works out which ones they are. After the deletion, the conversation goes on and leaves traces, and a new one can have the old
words again.
"""

import re
from collections import deque
from collections.abc import Callable, Collection, Iterable

from raven.agent.traces.deletion import Deletion
from raven.agent.traces.trace import ALL, Step, Trace
from raven.agent.traces.trace_log import Mlflow
from raven.core.events import Kind
from raven_interface.attachments import ATTACHMENTS, CHOSEN, OWN
from raven_interface.events import End
from raven_interface.tools import GET_FILE, GREP, READ, READS_NO_CHAT
from raven_interface.trace import CHATS, CLAUDE
from raven_interface.trace import Trace as Heard

ONE_CHAT = re.compile(rf"{re.escape(CHATS)}/(-?\d+)\.jsonl")
ONE_FILE = re.compile(rf"{re.escape(ATTACHMENTS)}/(-?\d+)/\d+/[^/]+")
OF_NO_CHAT = (f"{CHATS}/index.json", f"{CHATS}/stickers.jsonl")


class Traces:
    def __init__(self, mlflow: Mlflow | None, forgotten: Deletion, code_of: Callable[[int], str]) -> None:
        """Without `mlflow`, nothing here does anything."""
        self._mlflow = mlflow
        self._forgotten = forgotten
        self._code_of = code_of
        self._kept = deque[str](maxlen=20)  # The latest runs. The end of one can come twice, such as after a full disk.

    def number(self) -> int:
        """For work that starts now. Store it with the work. If something of its chats is edited or deleted before the trace is
        in MLflow, the trace never gets there."""
        return self._forgotten.number

    def keep(self, kind: Kind, run: str, end: End, why: str, reads: Collection[str], number: int, about: str) -> None:
        """One call for one trace, of an answer or of a side session. `reads` are the chats whose words can be in it: their
        numbers, or `ALL`. It never waits, and never fails. Without a trace in the end, there is none."""
        if self._mlflow is None or (its := end.trace) is None or run in self._kept:
            return
        self._kept.append(run)
        tokens: dict[str, int] = {}
        for step in its.steps:
            tokens |= {name: tokens.get(name, 0) + count for name, count in step.tokens.items()}
        new = Trace(
            kind=kind.value,
            why=why,
            run=run,
            chats=(ALL,) if ALL in reads else tuple(sorted(self._code_of(int(chat)) for chat in reads)),
            as_of=number,
            session=its.session,
            model=its.model,
            effort=its.effort,
            began=its.began,
            ended=its.ended,
            instructions=its.instructions,
            about=about,
            request={"asked": its.asked},
            answer=end.text,
            steps=tuple(Step(**dict(each)) for each in its.steps),
            tokens=tokens,
            cost=end.cost,
        )
        self._mlflow(new)

    def forget(self, corrected: Iterable[int | None]) -> None:
        """These files of the memory had something from a message that was edited or deleted: see `End.corrected`. Whatever
        read them can know it."""
        for chat in {*corrected}:
            if chat is None:
                self._forgotten.everything()
            else:
                self._forgotten.chat(chat)


def read(trace: Heard | None) -> set[str]:
    """The chats whose words this work can have seen: their numbers, or `ALL`. A shell can read any of them in any way, so
    only what surely looked at one chat, or at none, counts as that."""
    if trace is None or not trace.is_whole:
        return {ALL}
    found = set[str]()
    for step in trace.steps:
        if step.name == CLAUDE or step.name in READS_NO_CHAT:
            continue
        given = step.given if isinstance(step.given, dict) else {}
        path = str(given.get("file_path") if step.name == READ else given.get("path") if step.name == GREP else "")
        if one := ONE_CHAT.fullmatch(path) or ONE_FILE.fullmatch(path):
            found.add(one[1])
        elif step.name == GET_FILE and isinstance(given.get("chat"), int):
            found.add(str(given["chat"]))
        elif path not in OF_NO_CHAT:
            found.add(ALL)
    # What the owner sent here goes with the conversation, and a sticker is of no chat.
    return found - {str(OWN), str(CHOSEN)}
