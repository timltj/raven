"""Claude looks once at each sticker of the owner's packs, and says in a few words what is on it.

The bot brings the pictures to the agent, and a side session there describes them. It knows nothing of anyone: it gets the
pictures and their emojis. What Claude writes about a sticker is still a stranger's text, because the picture can say
anything. So it is short and has no private detail before it is stored, and later it is only data.

A pack can be large, change, or have a sticker that breaks a run. So a run gets a limited number, each try is noted on
the disk before it begins, and after two tries a sticker keeps only its emoji.
"""

from collections.abc import Callable, Sequence
from collections.abc import Set as AbstractSet
from contextlib import suppress
from dataclasses import dataclass, field
from functools import partial
from time import monotonic

from raven.agent.attachments import AgentFiles, Done
from raven.agent.client import AgentAwayError
from raven.agent.retry_policy import Tries, stats_of
from raven.agent.scheduler import NextRun
from raven.agent.work_requests import AGENT, AgentLink, Callbacks, Traced, WorkRequests
from raven.chats.state import File, Sticker
from raven.core import events as E
from raven.core.clock import DAY, MINUTE
from raven.core.events import FileIs, Kind, NotOpened, Why
from raven.core.log import Log
from raven.stickers.stickers import Stickers
from raven_interface.attachments import STICKERS as IN_AGENT
from raven_interface.events import End
from raven_interface.work import LookAtStickers

STICKERS = -5  # In place of the id of a chat, for the scheduler.
# Only one look goes on at a time, so all have the same id, and the agent forgets the one before. After a stop, the stickers
# come again as another try.
ID = f"{1:032x}"
MOST_AT_ONCE = 50  # In a run. The largest pack has 120.
MOST_AGAIN = 10  # In a run with those that had one already, so that it isn't the same run again.
MOST_TRIES = 2
SECONDS = 90  # To bring all stickers of a run to the agent.
MOST_SIGNS = 150  # Of what is stored about one.
RETRY = 5 * MINUTE  # Nobody waits for it. While Telegram gives nothing at all, each wait is twice as long,
LONGEST = DAY  # up to this.
TRIES = Tries(most=MOST_TRIES, after_away=RETRY, after_one=RETRY)
OUTAGE = (NotOpened.NO_ANSWER, NotOpened.NO_TIME)  # It says nothing about the sticker, so it costs no try.
CAN_PASS = (*OUTAGE, NotOpened.FAILED)  # Another try can go well.


@dataclass(frozen=True)
class _Look:
    stickers: Sequence[Sticker]  # The number of one is its place here, from 1.
    # The emojis come once the pictures are at the agent.
    work: LookAtStickers = field(default_factory=lambda: LookAtStickers(id=ID, emojis={}))
    opened: list[Done] = field(default_factory=list)  # What became of each picture. The thread of the run fills it.


class StickerDescriptions:
    """A `Source` of runs. Only one goes on at a time."""

    def __init__(
        self,
        agent: AgentLink,
        stickers: Stickers,
        files: AgentFiles,
        redact: Callable[[str], str],
    ) -> None:
        self._agent = agent
        self._stickers = stickers
        self._files = files
        self._redact = redact
        self._clock = agent.clock
        self._asking = WorkRequests[_Look](agent, TRIES)
        self._try_at = 0
        self._wait = RETRY

    def look_now(self) -> None:
        """The owner gave the bot a pack."""
        self._try_at, self._wait = 0, RETRY

    def waiting(self) -> list[Sticker]:
        """Each one that nobody has described yet, if there is a try left."""
        now = self._stickers.state.now
        found = {each.file: each for each in self._stickers.in_packs() if each.file not in now.shows}
        return [each for each in found.values() if now.tries.get(each.file, 0) < MOST_TRIES]

    def next_due(self) -> float | None:
        return self._asking.due(self._try_at) if self.waiting() else None

    def next_run(self, busy: AbstractSet[int]) -> NextRun | None:
        if AGENT in busy or self._asking.is_busy or not self._asking.can_ask:  # The owner waits for their answer first.
            return None
        if self._try_at > self._clock() or not (waiting := self.waiting()):
            return None
        if self._agent.health.problem:  # Else it would download all for nothing.
            self._try_at = int(self._clock()) + RETRY
            return None
        tries = self._stickers.state.now.tries
        new = [each for each in waiting if not tries.get(each.file)]
        look, log = _Look(new[:MOST_AT_ONCE] or waiting[:MOST_AGAIN]), self._agent.log.in_run(None)
        as_of, before = self._agent.traces.number(), 0 if new else 1  # All in a look had as many tries.
        # Before the run, so that a stop in the middle counts too. Else the same run could come at each start.
        self._count(look, before + 1)
        log.event(E.RUN_STARTED, kind=Kind.STICKERS, messages=0)
        callbacks = Callbacks[_Look](
            log,
            ask=partial(self._ask, look),
            answered=partial(self._answered, look, log),
            failures=lambda: before,
            again=partial(self._again, look, before),
            give_up=partial(self._give_up, log),
            trace=Traced(Kind.STICKERS, (), as_of),
        )
        return self._asking.run(look, STICKERS, callbacks)

    def _count(self, look: _Look, tries: int) -> None:
        """The owner can have removed a pack since."""
        there = {each.file for each in self._stickers.in_packs()}
        new = {each.file: tries for each in look.stickers if each.file in there}
        self._stickers.state.change(tries={**self._stickers.state.now.tries, **new})

    def _ask(self, look: _Look) -> End:
        """In the thread of the run. If there is no picture to ask about, the end is empty."""
        client, until = self._agent.client, monotonic() + SECONDS
        look.opened.extend([self._bring(number, each, until) for number, each in enumerate(look.stickers, 1)])
        seen = {
            number: sticker.emoji
            for number, (sticker, each) in enumerate(zip(look.stickers, look.opened, strict=True), 1)
            if _is_seen(each)
        }
        if not seen:
            return End()
        end = client.do(look.work.model_copy(update={"emojis": seen}), lambda event: None)
        with suppress(AgentAwayError):  # What it said counts. The next look takes the place of what is left there.
            for number in range(1, len(look.stickers) + 1):
                client.forget_file(IN_AGENT, number)
        return end

    def _bring(self, number: int, sticker: Sticker, until: float) -> Done:
        if monotonic() > until:
            return Done(why=NotOpened.NO_TIME)
        file = File(id=sticker.id, same=sticker.file, kind=sticker.kind, preview=sticker.preview)
        return self._files.bring((IN_AGENT, number), file)

    def _answered(self, look: _Look, log: Log, end: End) -> None:
        opened = look.opened
        if any(map(_is_seen, opened)):
            log.event(E.RUN_FINISHED, **stats_of(end).took)
        for each in opened:
            if not _is_seen(each) and each.why:
                log.event(E.FILE_NOT_OPENED, why=each.why)
        # The owner can have removed or changed a pack during the run. What was said about those stickers is dropped.
        there = {each.file for each in self._stickers.in_packs()}
        found = dict[str, str]()
        for number, text in end.shows.items():
            if not 0 < number <= len(opened) or not _is_seen(opened[number - 1]):
                continue
            if (file := look.stickers[number - 1].file) in there and (shows := self._clean(text)):
                found[file] = shows
        not_there = [
            (sticker.file, each.why) for sticker, each in zip(look.stickers, opened, strict=True) if not _is_seen(each)
        ]
        never = {file: MOST_TRIES for file, why in not_there if why not in CAN_PASS}
        now = self._stickers.state.now
        given_back = {file: now.tries.get(file, 1) - 1 for file, why in not_there if why in OUTAGE}
        self._stickers.state.change(
            shows={**now.shows, **found},
            tries={
                file: tries
                for file, tries in {**now.tries, **never, **given_back}.items()
                if file in there - found.keys()
            },
        )
        log.event(E.STICKERS_SEEN, looked=len(look.stickers), described=len(found))
        is_done = found.keys() | never.keys() >= {each.file for each in look.stickers} & there
        self._wait = RETRY if found else self._wait
        self._try_at = 0 if is_done else int(self._clock()) + self._wait
        self._wait = min(2 * self._wait, LONGEST)

    def _clean(self, text: str) -> str:
        """One line without a private detail or a sign that nobody can see."""
        line = "".join(sign for sign in " ".join(text.split()) if sign.isprintable())
        return self._redact(line)[:MOST_SIGNS].strip()

    def _again(self, look: _Look, before: int, failures: int, at: int) -> None:
        if failures == before:  # It says nothing about these stickers.
            self._count(look, before)
        self._try_at = at

    def _give_up(self, log: Log, why: Why, failures: int) -> None:
        """These keep only their emoji. The others still come."""
        self._try_at = int(self._clock()) + RETRY
        if self.waiting():
            log.event(E.RUN_WAITS, seconds=RETRY)


def _is_seen(done: Done) -> bool:
    return done.is_a in (FileIs.IMAGE, FileIs.VIDEO)
