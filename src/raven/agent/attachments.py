"""Attachments for the agent. The bot downloads each one as soon as it arrives, and the agent opens it.

What must be there follows from the messages alone: the attachments that came since the agent is in use, and those that Claude
asked for. If a message is edited, deleted or too old to be kept, its attachment goes there too. The agent never gets the
address of a download, because the token of the bot is in it.
"""

from collections.abc import Callable, Mapping, Sequence
from collections.abc import Set as AbstractSet
from dataclasses import dataclass
from functools import partial
from pathlib import Path
from time import monotonic

from raven.agent.client import AgentAwayError, AgentClient
from raven.agent.scheduler import NextRun, run_in_thread
from raven.chats.attachment_errors import in_words
from raven.chats.attachments import MOST_BYTES, for_claude
from raven.chats.imported_attachments import Download
from raven.chats.state import File
from raven.chats.store import ChatStore
from raven.core import events as E
from raven.core.events import FileIs, FileKind, NotOpened
from raven.core.log import Log
from raven.core.storage import Record, StateFile
from raven.telegram.api import FileTooLargeError, TelegramError, TelegramRejectedError
from raven_interface.attachments import CHOSEN, OWN, FileGiven

FILES = -3  # In place of the id of a chat, for the scheduler.
AT_ONCE = 3  # Downloads, so that a slow one doesn't hold up the others.
MOST_NEW = 5  # Of those that wait in one chat. The latest ones: Claude can still ask for the others.
SECONDS = 30  # For the download of one attachment with its preview.
AGAIN = 30  # Seconds until the next try, if the agent is away.
MOST_TRIES = 2  # If the agent stops each time that it opens this one, it can be the reason.
KEEPS_OWN = 50  # Of those that the owner sent to the bot. Claude can ask for them until `/clear`.

Key = tuple[int, int]  # The chat and the message.


class Given(Record):
    """The agent has this one, or knows why not."""

    chat: int
    message: int
    mark: str  # What Telegram calls the content. An edit can bring another one.
    why: NotOpened | None = None  # Also if there is a preview of it.


class Own(Record):
    message: int
    file: File


class FilesState(Record):
    since: int = 0  # The first start with the agent. What came before waits until Claude asks for it.
    given: list[Given] = []
    own: list[Own] = []


@dataclass(frozen=True)
class Done:
    is_a: FileIs | None = None
    size: int = 0
    why: NotOpened | None = None


class AttachmentLostError(AgentAwayError):
    """The agent was there, and went away while it had this one."""


class AgentFiles:
    """A `Source` of runs. Each one brings one attachment to the agent, or takes one away."""

    def __init__(
        self,
        folder: Path,
        client: AgentClient,
        chats: ChatStore,
        download: Download,
        clock: Callable[[], float],
        log: Log,
        stickers: Callable[[], Mapping[int, File]] = dict,
    ) -> None:
        """`stickers`: those of the owner, by their id as a number. Claude can ask for one."""
        self._stickers = stickers
        self._client = client
        self._chats = chats
        self._download = download
        self._clock = clock
        self._log = log
        self._state = StateFile(folder / "files.json", FilesState())
        if self._state.was_damaged:
            log.event(E.FILE_DAMAGED)
        if not self._state.now.since:
            self._state.change(since=int(clock()))
        self._versions: dict[int, str] = {}  # Of the chats, when `_there` was read.
        self._there: dict[int, dict[int, tuple[int, File]]] = {}  # Each attachment of a chat, and when it came.
        # Claude waits for these: whom to tell, by the id of the event. After a restart, the agent says it again.
        self._wanted: dict[Key, dict[str, Callable[[], object]]] = {}
        self._running: set[Key] = set()
        self._tries: dict[Key, int] = {}
        self._try_at = 0.0

    def sent_to_bot(self, message: int, file: File) -> None:
        others = [each for each in self._state.now.own if each.message != message]
        self._state.change(own=[*others, Own(message=message, file=file)][-KEEPS_OWN:])

    def forget_own(self) -> None:
        """`/clear`: what the owner sent goes with the conversation."""
        self._state.change(own=[])

    def wanted(self, chat: int, message: int, event: str, tell: Callable[[], object]) -> None:
        """`tell` is called when the agent has it, or knows why not. The same event can come again."""
        self._wanted.setdefault((chat, message), {})[event] = tell

    def are_there(self, chat: int, messages: Sequence[int]) -> bool:
        """If the agent has these attachments, or knows why not. What is missing comes first now."""
        self._look()
        given = {each.message: each for each in self._state.now.given if each.chat == chat}
        missing = []
        for each in messages:
            its, key = given.get(each), (chat, each)
            # One that was left out can be among the latest ones now, if newer ones were deleted.
            if its is None or its.mark != _mark(self._file(key)) or its.why is NotOpened.TOO_MANY:
                missing.append(key)
                self._wanted.setdefault(key, {})
        return not missing

    def file(self, chat: int, message: int) -> File | None:
        return self._file((chat, message))

    # --- the runs ---

    def next_due(self) -> float | None:
        return self._try_at if self._next() else None

    def next_run(self, busy: AbstractSet[int]) -> NextRun | None:
        self._look()
        self._leave_out()
        if self._clock() < self._try_at or (found := self._next()) is None:
            return None
        key, file, must_go = found
        self._running.add(key)
        if must_go:
            return NextRun(
                FILES,
                ask=partial(self._client.forget_file, *key),
                finish=lambda _: self._gone(key),
                fail=partial(self._failed, key, file),
            )
        return NextRun(
            FILES,
            ask=partial(self._give, key, file, key in self._wanted),
            finish=partial(self._given, key, file),
            fail=partial(self._failed, key, file),
        )

    def _next(self) -> tuple[Key, File | None, bool] | None:
        """What to do now, and if it must go."""
        for key in self._wanted:
            if key not in self._running:
                return key, self._file(key), False
        for each in self._state.now.given:
            key = each.chat, each.message
            file = self._file(key)
            if key not in self._running and (file is None or _mark(file) != each.mark):
                return key, file, True
        new = (key for keys in self._new().values() for key in reversed(keys) if key not in self._running)
        return next(((key, self._file(key), False) for key in new), None)

    def _new(self) -> dict[int, list[Key]]:
        """What the agent doesn't have yet, for each chat, the oldest first."""
        since, given = self._state.now.since, {(each.chat, each.message) for each in self._state.now.given}
        return {
            chat: [(chat, each) for each in sorted(files) if files[each][0] >= since and (chat, each) not in given]
            for chat, files in self._there.items()
        }

    def _leave_out(self) -> None:
        for keys in self._new().values():
            for key in keys[:-MOST_NEW]:
                if key not in self._running and key not in self._wanted:
                    self._keep(key, self._file(key), NotOpened.TOO_MANY)

    def _look(self) -> None:
        """Bring `_there` up to date."""
        versions = {chat: self._chats.version(chat) for chat in self._chats.all()}
        for chat, version in versions.items():
            if self._versions.get(chat) != version:
                messages = self._chats.with_files(self._chats.messages(chat))
                self._there[chat] = {each.id: (each.at, each.file) for each in messages if each.file}
        for chat in self._versions.keys() - versions.keys():
            del self._there[chat]
        self._versions = versions
        self._there[OWN] = {each.message: (self._state.now.since, each.file) for each in self._state.now.own}
        self._there[CHOSEN] = {
            number: (0, file) for number, file in self._stickers().items()
        }  # 0: only if Claude asks.

    def _file(self, key: Key) -> File | None:
        chat, message = key
        return self._there.get(chat, {}).get(message, (0, None))[1]

    # --- in the thread of a run ---

    def _give(self, key: Key, file: File | None, is_wanted: bool) -> Done:
        """Whatever is wrong with it, Claude hears why. Only without the agent does it come again."""
        if not is_wanted:
            self._client.forget_file(*key)  # If the agent is away, nothing is downloaded.
        try:
            return self.bring(key, file)
        except AgentAwayError:
            raise AttachmentLostError from None

    def bring(self, key: Key, file: File | None) -> Done:
        """Download it, and give it to the agent. It touches nothing here, so any run can use it."""
        until = monotonic() + SECONDS
        about = for_claude(file) if file else {}
        why = _why_not(file)
        if file and why is None:
            content = self._get(file.id, until)
            if isinstance(content, bytes):
                opened = self._client.give_file(*key, FileGiven(about=about), content)
                if opened.kind:
                    return Done(FileIs(opened.kind), len(content))
                content = NotOpened(opened.why)
            why = content
        why = why or NotOpened.GONE
        preview = self._get(file.preview, until) if file and file.preview else b""
        preview = preview if isinstance(preview, bytes) else b""
        given = FileGiven(about=about, why=why, problem=in_words(file, why))
        opened = self._client.give_file(*key, given, preview)
        return Done(FileIs(opened.kind) if opened.kind else None, len(preview), why)

    def _get(self, number: str, until: float) -> bytes | NotOpened:
        seconds = until - monotonic()
        try:
            # In a thread of its own, because an answer that comes in slowly can take longer than any limit of the client.
            content: bytes = run_in_thread(lambda: self._download(number, MOST_BYTES, seconds)).result(max(0, seconds))
            return content
        except FileTooLargeError:
            return NotOpened.TOO_LARGE
        except TelegramRejectedError as error:  # 429: too many calls just now.
            return NotOpened.NO_ANSWER if error.code == 429 else NotOpened.GONE
        except TelegramError, TimeoutError:
            return NotOpened.NO_ANSWER

    # --- the end of a run ---

    def _given(self, key: Key, file: File | None, done: Done) -> None:
        self._keep(key, file, done.why)
        self._running.discard(key)
        if done.is_a:
            self._log.event(E.FILE_OPENED, kind=done.is_a, size=done.size // 1024, preview=done.why is not None)
        if done.why:
            self._log.event(E.FILE_NOT_OPENED, why=done.why)

    def _keep(self, key: Key, file: File | None, why: NotOpened | None) -> None:
        its = Given(chat=key[0], message=key[1], mark=_mark(file), why=why)
        self._state.change(given=[*self._others(key), its])
        self._tries.pop(key, None)
        for tell in self._wanted.get(key, {}).values():
            tell()
        self._wanted.pop(key, None)  # Only now: after an `OSError`, all of this happens again.

    def _gone(self, key: Key) -> None:
        self._state.change(given=self._others(key))
        self._running.discard(key)

    def _others(self, key: Key) -> list[Given]:
        return [each for each in self._state.now.given if (each.chat, each.message) != key]

    def _failed(self, key: Key, file: File | None, error: BaseException) -> None:
        self._running.discard(key)
        self._try_at = self._clock() + AGAIN
        if isinstance(error, AttachmentLostError) or not isinstance(error, AgentAwayError):
            self._tries[key] = self._tries.get(key, 0) + 1
            if self._tries[key] >= MOST_TRIES:
                self._keep(key, file, NotOpened.FAILED)
                self._log.event(E.FILE_NOT_OPENED, why=NotOpened.FAILED)


def _mark(file: File | None) -> str:
    """The import gives some no number, and those can't change."""
    return (file.same or file.id or file.preview) if file else ""


def _why_not(file: File | None) -> NotOpened | None:
    """What is clear without a download."""
    if file is None:
        return NotOpened.GONE
    if file.kind in (FileKind.VOICE_MESSAGE, FileKind.SONG):
        return NotOpened.ONLY_SOUND
    if file.kind is FileKind.ANIMATED_STICKER:
        return NotOpened.OTHER_KIND
    if file.too_large:
        return NotOpened.TOO_LARGE
    return None if file.id else NotOpened.NOT_EXPORTED
