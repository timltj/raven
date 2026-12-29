"""The order in which the agent gets what the owner typed. It is a plain rule, without Telegram, a disk or the agent.

`after` gets the queue and what happened, and gives back the new queue and what is to do. The new one is stored first, and then
that is done. So a stop in between loses nothing: what has no end yet is still in the queue, and goes to the agent once more
with the same id.
"""

from collections.abc import Sequence
from dataclasses import dataclass, field, fields, replace

from raven.chats.state import OldCard
from raven.core.storage import Record
from raven_interface.work import NewConversation, Words

MOST = 6  # Streams for words at once. What the owner types during an answer goes to the agent at once.


class Asked(Record):
    """Work that has no end yet."""

    work: Words | NewConversation
    question: int  # The message of the owner. The answer hangs on it.
    as_of: int = 0  # From `Traces.number`, when they typed it.
    card: OldCard | None = None  # That they replied to.
    quotes: bool = False  # A message that this conversation may not know. Nobody knows whose words are in it.
    album: str = ""  # Telegram's name for the photos that belong together.
    not_before: int = 0


@dataclass(frozen=True)
class Streams:
    """What goes on with the agent now, by the ids of the work. It isn't stored: after a restart, there are no streams."""

    open: frozenset[str] = frozenset()
    taken: frozenset[str] = frozenset()  # Those of them that the agent has on its disk.
    stopped: frozenset[str] = frozenset()  # The owner wants these to end.
    told: frozenset[str] = frozenset()  # Those of them that the agent heard of in this stream.


@dataclass(frozen=True)
class Queue:
    asked: Sequence[Asked] = field(default_factory=list)  # In the order in which the owner typed.
    last: int = 0  # The last message of the owner that came here. An update can come twice.
    try_at: int = 0  # While Claude can't work for anyone.
    streams: Streams = Streams()

    def with_asked(self, asked: Sequence[Asked]) -> Queue:
        """After an end. Nothing is left of the streams of what is over."""
        ids = {each.work.id for each in asked}
        left = {each.name: getattr(self.streams, each.name) & ids for each in fields(Streams)}
        return replace(self, asked=asked, streams=Streams(**left))


# --- what can happen ---


@dataclass(frozen=True)
class Came:
    """Words of the owner, or `/clear`. It waits in the same line, because what they typed after it belongs to the new one."""

    new: Asked


@dataclass(frozen=True)
class Photo:
    """One more photo of the album for which `takes_photo` said yes."""

    message: int
    text: str


@dataclass(frozen=True)
class InVain:
    """The owner answered a question of Claude, and Claude may not have that. Now it goes there like all other words."""

    new: Asked


@dataclass(frozen=True)
class StopTapped:
    question: int


@dataclass(frozen=True)
class Took:
    """The agent has this work on its disk."""

    work: str


@dataclass(frozen=True)
class Lost:
    """The agent went away during this stream."""

    work: str


@dataclass(frozen=True)
class NotTold:
    """The agent didn't hear of the stop."""

    work: str


@dataclass(frozen=True)
class Look:
    """The loop can do something now."""

    now: float
    can_ask: bool  # If the agent takes new work.


Happened = Came | Photo | InVain | StopTapped | Took | Lost | NotTold | Look


# --- what is to do ---


@dataclass(frozen=True)
class HandOver:
    asked: Asked


@dataclass(frozen=True)
class Stop:
    work: str


def after(queue: Queue, happened: Happened) -> tuple[Queue, HandOver | Stop | None]:
    asked, streams = queue.asked, queue.streams
    match happened:
        case Came(new) if new.question > queue.last:
            queue = replace(queue, asked=[*asked, new], last=new.question)
        case Photo(message, text) if message > queue.last:
            queue = replace(queue, asked=[*asked[:-1], _with_photo(asked[-1], message, text)], last=message)
        case InVain(new) if not any(_makes_needless(each, new) for each in asked):
            queue = replace(queue, asked=sorted([*asked, new], key=lambda each: each.question))
        case StopTapped(question):
            its = {each.work.id for each in asked if each.question == question}
            queue = replace(queue, streams=replace(streams, stopped=streams.stopped | its))
        case Took(work) if work in streams.open:
            queue = replace(queue, streams=replace(streams, taken=streams.taken | {work}))
        case Lost(work):  # A stop still counts in the next stream.
            left = Streams(streams.open - {work}, streams.taken - {work}, streams.stopped, streams.told - {work})
            queue = replace(queue, streams=left)
        case NotTold(work):
            queue = replace(queue, streams=replace(streams, told=streams.told - {work}))
        case Look(now, can_ask):
            return _next(queue, now, can_ask)
    return queue, None


def _next(queue: Queue, now: float, can_ask: bool) -> tuple[Queue, HandOver | Stop | None]:
    streams = queue.streams
    for work in sorted((streams.stopped & streams.taken) - streams.told):
        return replace(queue, streams=replace(streams, told=streams.told | {work})), Stop(work)
    if not can_ask or now < queue.try_at or len(streams.open) >= MOST:
        return queue, None
    for each in queue.asked:
        if each.work.id not in streams.open:
            if now < each.not_before:
                break
            return replace(queue, streams=replace(streams, open=streams.open | {each.work.id})), HandOver(each)
        if each.work.id not in streams.taken:
            break  # Only after the agent has all that came before it. So it gets everything in the order of the owner.
    return queue, None


def due(queue: Queue) -> float | None:
    """When the next words can go to the agent. None if none wait."""
    waiting = (each for each in queue.asked if each.work.id not in queue.streams.open)
    return next((float(max(queue.try_at, each.not_before)) for each in waiting), None)


def takes_photo(queue: Queue, album: str) -> bool:
    """If one more photo of this album belongs to what the owner sent last. Not if that is with the agent already."""
    last = queue.asked[-1] if queue.asked else None
    return bool(album and last and last.album == album and last.work.id not in queue.streams.open)


def _with_photo(asked: Asked, message: int, text: str) -> Asked:
    work = asked.work
    assert isinstance(work, Words)
    all_text = "\n".join(filter(None, (work.text, text)))
    return asked.with_new(work=work.model_copy(update={"files": [*work.files, message], "text": all_text}))


def _makes_needless(there: Asked, new: Asked) -> bool:
    """It is there already, or belongs to a conversation that goes."""
    is_later = isinstance(there.work, NewConversation) and there.question > new.question
    return there.question == new.question or is_later
