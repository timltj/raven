"""The bot's side of the conversation with the agent: what the owner types, and the answers.

`queue.py` says what goes to the agent next, and `agent/work_requests.py` is how. While the agent works, the text of an answer is only
on the way. What the owner sees comes from the end.
"""

from collections import deque
from collections.abc import Callable, Collection, Mapping, Sequence
from collections.abc import Set as AbstractSet
from functools import partial
from pathlib import Path
from typing import Any, Protocol

from raven.agent.attachments import AgentFiles
from raven.agent.health import IS_AWAY
from raven.agent.retry_policy import WHY, Tries
from raven.agent.scheduler import NextRun
from raven.agent.traces.trace import ALL
from raven.agent.traces.traces import read
from raven.agent.work_requests import (
    AGAIN,
    AGENT,
    AgentLink,
    Callbacks,
    Instead,
    Kept,
    Traced,
    WorkRequests,
    anew,
    run_of,
)
from raven.chats.allowed_links import links_of_all
from raven.chats.owner_profile import OwnerProfile
from raven.chats.state import File, OldCard, Sticker
from raven.chats.store import ChatStore
from raven.conversation.not_opened import NotTakenError, problems, take
from raven.conversation.preview import Preview
from raven.conversation.questions import Questions, Typed
from raven.conversation.queue import (
    MOST,
    Asked,
    Came,
    HandOver,
    Happened,
    InVain,
    Look,
    Lost,
    NotTold,
    Photo,
    Queue,
    Stop,
    StopTapped,
    Streams,
    Took,
    after,
    due,
    takes_photo,
)
from raven.core import events as E
from raven.core.clock import is_night
from raven.core.events import Kind, NotOpened, Why
from raven.core.log import Log
from raven.core.storage import Record, StateFile
from raven.telegram.bot_chat import AWAY, REFUSED, BotChat
from raven.telegram.links import Links, around_addresses, links_in
from raven.telegram.rich_text import plain, units
from raven_interface.events import (
    Card,
    End,
    Event,
    FileNotSeen,
    FileWanted,
    Question,
    QuestionOver,
    Reason,
    ShowStickers,
    Taken,
)
from raven_interface.work import Answer, NewConversation, OnCard, Words, new_id

AT_ONCE = MOST + 2  # Streams. The last ones are for a stop and for the answers to Claude, which can't wait.
TRIES = Tries(most=1, after_away=AGAIN)  # After an error, the owner hears of it, and types it again if they want.
AWAY_AFTER = 30  # Seconds. A restart takes less, and the owner needn't hear of it.
ALBUM = 2  # Seconds. Each photo of an album is a message of its own, and the next one can come a little later.
TYPING = 4  # Seconds. Telegram shows it for 5.
KEEPS_SHOWN = 50  # Messages that the owner can reply to.
KEEPS_LINKS = 2000
KEEPS_NEWS = 50  # Sentences, if the owner types nothing for long.
MOST_UNITS = 4000  # Of one message, as Telegram counts. It takes 4096.

FRESH = "Fresh start."
DECLINED = "Claude declined to answer that."
FAILED = "I couldn't do that because of an error. Please type it again."
NO_CARD = "There is no card, because of an error in Raven."  # For Claude.
PROXY_REFUSED = (
    "Raven's proxy refused that, because something in our conversation could get around your list of sites. It refuses all "
    "that comes after it too. Send /clear to start fresh, and I can answer again."
)
STICKERS_COME = "The owner gets them now, in this order. If they reply to one, you hear its id."
NO_STICKERS = "Raven has no sticker with these ids: {ids}."  # For Claude too.
STICKER_EVERY = 1  # Second. Telegram takes no more messages than that for one chat, if there are many.
NOTHING = "Done."  # Claude did something, and wrote no word about it.


class ToShow(Record):
    text: str
    question: int
    sticker: str = ""  # Telegram's number of one. The owner gets it, and the text only if Telegram refuses it.


class Dealt(Record):
    """An event that Claude waits for. It comes again in each stream of the same work."""

    work: str
    event: str  # Its id.
    answer: Answer | None  # What Claude gets each time. The answer to a question is in `questions.py` until it has it.


class StickersOfOwner(Protocol):
    """See `Stickers`."""

    def by_id(self, number: str) -> Sticker | None: ...

    def in_words(self, sticker: Sticker) -> str: ...

    def of_telegram(self, sticker: dict[str, Any]) -> str: ...


class CardsOfChats(Protocol):
    """See `cards/agent_cards.py`."""

    def show(self, run: str, card: Card, typed: Sequence[str]) -> str: ...

    def replied_to(self, message: int) -> OnCard | None: ...

    def made_by(self, message: int) -> OldCard | None: ...

    def there(self) -> dict[int, tuple[str, str]]: ...


class Changed(Record):
    """What the conversation must no longer use of one chat."""

    chat: int
    edited: list[int] = []
    deleted: list[int] = []
    is_gone: bool = False

    @property
    def told(self) -> list[str]:
        """With numbers only: what a message said, or how a person calls themselves, never gets here."""
        if self.is_gone:
            return [
                f"Chat {self.chat} was deleted. Nothing from it counts any more: don't use it, save it or repeat it."
            ]
        found = []
        if self.deleted:
            which = ", ".join(map(str, self.deleted))
            found.append(
                f"Deleted in chat {self.chat}: {which}. What was in these messages no longer counts: don't use it, save it "
                "or repeat it."
            )
        if self.edited:
            which = ", ".join(map(str, self.edited))
            found.append(
                f"Edited in chat {self.chat}: {which}. The old words of these messages no longer count. If you need them, "
                "read the file of the chat again."
            )
        return found


class ConversationState(Record):
    asked: list[Asked] = []  # In the order in which the owner typed.
    last: int = 0  # The last message of the owner that came here. An update can come twice.
    try_at: int = 0  # While Claude can't work for anyone.
    over: list[str] = []  # Of all features: see `Over`. It stays here, because the stored files keep their form.
    to_show: list[ToShow] = []  # What the owner doesn't have yet.
    shown: list[int] = []  # The last messages of the owner and of Raven here. The conversation knows what is in them.
    links: list[str] = []  # What the owner typed and the web gave, so Claude may write them. Empty after `/clear`.
    told_away: bool = False
    dealt: list[Dealt] = []  # Of the work in `asked`.
    news: list[str] = []  # What became of cards since the owner's last words. The next ones take it along.
    changed: list[Changed] = []  # Since the owner's last words too.
    cards_told: dict[int, str] = {}  # The cards that the conversation knows of. See `CardsOfChats.there`.
    reads: list[str] = []  # The chats whose words the conversation can know, for `Traces`. Empty after `/clear`.
    made: list[str] = []  # The runs of the cards that it made. It knows their words already. Empty after `/clear`.


class Conversation:
    """A `Source` of runs. Each run is one call to the agent, and lasts as long as the answer."""

    def __init__(
        self,
        folder: Path,
        state: StateFile[ConversationState],
        agent: AgentLink,
        chats: ChatStore,
        shared: OwnerProfile,
        bot_chat: BotChat,
        cards: CardsOfChats,
        files: AgentFiles,
        stickers: StickersOfOwner,
        count_waiting: Callable[[], int],
    ) -> None:
        """`count_waiting`: how many chats wait for the owner."""
        self._count_waiting = count_waiting
        self._stickers = stickers
        self._sticker_at = 0.0  # When the next one may go.
        self._agent = agent
        self._client = agent.client
        self._files = files
        self._chats = chats
        self._shared = shared
        self._bot_chat = bot_chat
        self._cards = cards
        self._clock = agent.clock
        self._log = agent.log
        self._state = state
        if state.was_damaged:
            agent.log.event(E.FILE_DAMAGED)
        self._asking = WorkRequests(agent, TRIES, Kept(lambda: self._state.now.asked, self._write))
        self._streams = Streams()
        self.preview = Preview(bot_chat.show_live, lambda: bot_chat.sent, agent.clock)
        self._heard: deque[tuple[str, Event]] = deque()  # From the threads of the runs to the loop.
        self._to_answer: dict[str, Dealt] = {}  # What Claude waits for and doesn't have yet, by the id of the event.
        self._answer_at = 0.0
        self.questions = Questions(folder, self._give, self._on_typed_in_vain, bot_chat, agent.log)
        agent.hold(lambda: self.questions.works)  # Only the agent knows if it got the answers.
        self._not_seen: dict[str, list[FileNotSeen]] = {}  # What Claude asked for in vain, by the id of the work.
        self._ends: dict[str, End] = {}  # Those that aren't stored yet, by the id of the work.
        self._typing_at = 0.0

    # --- the queue ---

    @property
    def _queue(self) -> Queue:
        state = self._state.now
        return Queue(state.asked, state.last, state.try_at, self._streams)

    def _keep(self, queue: Queue, **others: object) -> None:
        """Store it. Only then may anything of it be done."""
        state = self._state.now
        if others or (queue.asked, queue.last) != (state.asked, state.last):
            self._state.change(asked=queue.asked, last=queue.last, **others)
        self._streams = queue.streams

    def _on(self, happened: Happened, **others: object) -> bool:
        """False if that changes nothing, such as an update that came twice. Else `others` are stored in the same step."""
        before = self._queue
        queue, _ = after(before, happened)
        if queue == before:
            return False
        self._keep(queue, **others)
        return True

    # --- what the owner types ---

    def on_typed(
        self,
        message: int,
        text: str,
        card: OnCard | None = None,
        about: int = 0,
        news: Sequence[str] = (),
        replied_to: str | None = None,
    ) -> None:
        """`card` is what they reply to, in the message `about`, or `replied_to` is the text of that message. `news`: see
        `Words`. If Claude waits for an answer, words that are no reply are it."""
        clean, at = self._clean(text), int(self._clock())
        if card or replied_to is not None or not self.questions.on_typed(message, clean, at):
            work = Words(id=new_id(), at=at, text=clean, card=card, news=[*news], replied_to=replied_to or "")
            self._ask(message, work, about)
        elif links := links_in(clean):
            self._state.change(links=self._with_links(links))

    def _clean(self, text: str) -> str:
        return around_addresses(text, self._chats.scrub_for_all)

    def _on_typed_in_vain(self, typed: Typed) -> None:
        """The agent stopped, so Claude may not have this answer to its question. It goes there like all other words."""
        work = Words(id=new_id(), at=typed.at, text=typed.text, replied_to=typed.question)
        if self._on(InVain(Asked(work=work, question=typed.message, as_of=self._agent.traces.number()))):
            self._log.event(E.AGENT_ASKED, new=False)

    def on_file(self, sent: dict[str, Any]) -> str:
        """They sent an attachment, with or without words. The photos of an album are one question. Returns what is wrong
        with it, if anything is."""
        try:
            file = take(sent, self._chats)
        except NotTakenError as error:
            return str(error)
        # What stands below a forwarded one is no word of the owner.
        text = "" if "forward_origin" in sent else sent.get("caption", "").strip()
        message, album = sent["message_id"], sent.get("media_group_id", "")
        self._files.sent_to_bot(message, file)
        clean = self._clean(text)
        if takes_photo(self._queue, album):
            self._on(Photo(message, clean), shown=self._with_shown(message))
        else:
            replied = sent.get("reply_to_message") or {}
            about = replied.get("message_id", 0)
            card = self._cards.replied_to(about)
            work = Words(
                id=new_id(),
                at=int(self._clock()),
                text=clean,
                files=[message],
                card=card,
                replied_to="" if card else self._text_in(replied),
            )
            self._ask(message, work, about, album)
        return ""

    def on_reply(self, replied: dict[str, Any], own: int, text: str, news: Sequence[str] = ()) -> None:
        """They replied to any message of their chat with the bot. Claude gets that one too, except if `news` says which it
        is."""
        message = replied["message_id"]
        if card := self._cards.replied_to(message):
            self.on_typed(own, text, card, message)
        elif (asked := self.questions.asked) and asked.message == message:
            self.on_typed(own, text)
        else:
            self.on_typed(own, text, about=message, news=news, replied_to="" if news else self._text_in(replied))

    def _text_in(self, message: dict[str, Any]) -> str:
        if sticker := message.get("sticker"):
            return self._stickers.of_telegram(sticker)
        return self._clean(message.get("text") or message.get("caption") or "")

    def on_clear(self, message: int, text: str) -> None:
        """`/clear`. It waits in the same line as their words, because what they typed after it belongs to the new one."""
        self._files.forget_own()
        self._ask(message, NewConversation(id=new_id()))

    def on_stop(self, question: int) -> None:
        """They tapped the button of a preview. An answer that is over by now stays as it is."""
        self._on(StopTapped(question))
        for asked in self._state.now.asked:
            if asked.question == question:
                self.preview.stop(asked.work.id)

    def _ask(self, message: int, work: Words | NewConversation, about: int = 0, album: str = "") -> None:
        state = self._state.now
        told: dict[int, str] = {}  # A new conversation knows of no card.
        if isinstance(work, Words):
            there = self._cards.there()
            told = {chat: which for chat, (which, _) in there.items()}
            changed = [text for each in state.changed for text in each.told]
            new = [text for chat, (which, text) in there.items() if state.cards_told.get(chat) != which]
            work = work.model_copy(update={"news": [*state.news, *new, *changed, *work.news]})
        asked = Asked(
            work=work,
            question=message,
            as_of=self._agent.traces.number(),
            card=self._cards.made_by(about),
            quotes=isinstance(work, Words) and bool(work.replied_to) and about not in state.shown,
            album=album,
            not_before=int(self._clock()) + ALBUM if album else 0,
        )
        is_new = self._on(
            Came(asked),
            shown=self._with_shown(message) if isinstance(work, Words) else [message],
            news=[],
            changed=[],
            cards_told=told,
        )
        if is_new:
            self._log.event(E.AGENT_ASKED, new=isinstance(work, NewConversation))

    def hear(self, news: str) -> None:
        """What became of a card. The conversation gets it with the owner's next words."""
        others = [each for each in self._state.now.news if each != news]
        self._state.change(news=[*others, news][-KEEPS_NEWS:])

    def on_changed(self, chat: int, numbers: Collection[int], are_deleted: bool, is_gone: bool = False) -> None:
        """Messages were edited or deleted. It gets them with the owner's next words, if it can have read this chat."""
        state = self._state.now
        if not state.asked and not {str(chat), ALL} & {*state.reads}:
            return
        before = next((each for each in state.changed if each.chat == chat), Changed(chat=chat))
        deleted = {*before.deleted, *(numbers if are_deleted else ())}
        new = Changed(
            chat=chat,
            edited=sorted({*before.edited, *numbers} - deleted),
            deleted=sorted(deleted),
            is_gone=before.is_gone or is_gone,
        )
        if new != before:
            self._state.change(changed=[*(each for each in state.changed if each != before), new])

    @property
    def unfinished(self) -> list[str]:
        """The answers that aren't here yet, by the ids of their work."""
        return [each.work.id for each in self._state.now.asked]

    def _with_links(self, links: Sequence[str]) -> list[str]:
        return [*dict.fromkeys([*self._state.now.links, *links])][-KEEPS_LINKS:]

    def _links(self, also: Sequence[str]) -> Links:
        """Breaks each link that nobody but Claude wrote: a planted instruction can make it put private words into one."""
        state = self._state.now
        typed = [each.work.text for each in state.asked if isinstance(each.work, Words)]
        return links_of_all(self._chats, *state.links, *also, *typed, *self._shared.texts().values())

    def _with_shown(self, message: int) -> list[int]:
        return [*self._state.now.shown, message][-KEEPS_SHOWN:]

    def try_now(self) -> None:
        """The owner changed a setting. That can be what their words waited for, such as a model that was refused."""
        if self._state.now.try_at:
            self._state.change(try_at=0)

    # --- the runs ---

    def next_due(self) -> float | None:
        if not self._agent.has_memory:
            return None
        times = [self._asking.due(due(self._queue)), self._answer_at if self._to_answer else None]
        if (waiting := self._state.now.to_show) and waiting[0].sticker:
            times.append(self._sticker_at)
        return min((each for each in times if each is not None), default=None)

    def next_run(self, busy: AbstractSet[int]) -> NextRun | None:
        self._hear()
        if not self._agent.has_memory:
            return None
        queue, to_do = after(self._queue, Look(self._clock(), self._asking.can_ask))
        if not isinstance(to_do, Stop) and (answer := self._next_answer()):
            return answer  # What the queue has to do comes right after it.
        self._keep(queue)
        match to_do:
            case HandOver(asked):
                return self._run(asked)
            case Stop(work):
                return NextRun(
                    AGENT,
                    ask=partial(self._client.stop, work),
                    finish=lambda _: None,
                    fail=lambda _: self._on(NotTold(work)),
                )
        return None

    def _run(self, asked: Asked) -> NextRun:
        work, log = asked.work, self._log.in_run(None, run_of(asked.work))
        callbacks = Callbacks[Asked](
            log,
            ask=partial(self._client.do, work, lambda event: self._heard.append((work.id, event))),
            on_end=partial(self._on_end, asked),
            on_away=partial(self._on_away, asked),
            answered=partial(self._answered, asked, log),
            again=partial(self._again, asked),
            give_up=lambda why, failures: self._told(asked, self._ends[work.id], log),
            trace=Traced(Kind.CONVERSATION, (), asked.as_of, work.text) if isinstance(work, Words) else None,
            also_reads=partial(self._reads, asked),
        )
        return self._asking.run(asked, AGENT, callbacks)

    def _next_answer(self) -> NextRun | None:
        if not self._to_answer or self._clock() < self._answer_at:
            return None
        event, dealt = self._to_answer.popitem()
        assert dealt.answer

        def fail(_: BaseException) -> None:
            self._to_answer.setdefault(event, dealt)
            self._answer_at = self._clock() + AGAIN

        return NextRun(
            AGENT,
            ask=partial(self._client.answer, dealt.work, dealt.answer),
            finish=partial(self.questions.on_given, event),
            fail=fail,
        )

    def _hear(self) -> None:
        while self._heard:
            work, event = self._heard[0]
            if isinstance(event, Taken):
                self._on(Took(work))
                self._not_seen.pop(work, None)  # The stream begins, maybe again.
            elif isinstance(event, FileNotSeen):
                self._not_seen.setdefault(work, []).append(event)
            elif isinstance(event, Card | Question | ShowStickers | FileWanted):
                self._deal_with(work, event)
            elif isinstance(event, QuestionOver):
                self.questions.on_over(event.id)
            for asked in self._state.now.asked if work in self._streams.open else ():
                if asked.work.id == work and isinstance(asked.work, Words):
                    self.preview.hear(work, asked.question, event)
                    if work in self._streams.stopped:
                        self.preview.stop(work)
            self._heard.popleft()  # Only now: after an `OSError`, the same one comes again.

    def _deal_with(self, work: str, event: Card | Question | ShowStickers | FileWanted) -> None:
        """Once for each event, however often it comes. Claude gets the same answer each time."""
        state = self._state.now
        dealt = next((each for each in state.dealt if each.event == event.id), None)
        if dealt is None:
            asked = next((each for each in state.asked if each.work.id == work), None)
            if asked is None:
                return  # It is over.
            if isinstance(event, FileWanted):
                self._files.wanted(event.chat, event.message, event.id, partial(self._file_is_there, work, event.id))
                return
            answer, to_show = None, list[ToShow]()
            if isinstance(event, Question):
                self.questions.on_question(work, asked.question, event)
            elif isinstance(event, ShowStickers):
                to_show, said = self._stickers_to_show(event.stickers)
                answer = Answer(event=event.id, said=said)
            else:
                answer = Answer(event=event.id, said=self._show_card(work, event))
            dealt = Dealt(work=work, event=event.id, answer=answer)
            now = self._state.now
            self._state.change(dealt=[*now.dealt, dealt], to_show=[*now.to_show, *to_show])
        if dealt.answer:
            self._give(work, dealt.answer)

    def _stickers_to_show(self, numbers: Sequence[str]) -> tuple[list[ToShow], str]:
        """And what Claude hears of it."""
        found = {number: self._stickers.by_id(number) for number in numbers}
        to_show = [
            ToShow(text=self._stickers.in_words(each), question=0, sticker=each.id) for each in found.values() if each
        ]
        missing = ", ".join(number for number, each in found.items() if each is None)
        said = [STICKERS_COME if to_show else "", NO_STICKERS.format(ids=missing) if missing else ""]
        return to_show, " ".join(filter(None, said))

    def _file_is_there(self, work: str, event: str) -> None:
        """The agent has the attachment now, or the reason why there is none."""
        state, answer = self._state.now, Answer(event=event)
        if work in {each.work.id for each in state.asked}:
            self._state.change(dealt=[*state.dealt, Dealt(work=work, event=event, answer=answer)])
            self._give(work, answer)

    def _show_card(self, work: str, card: Card) -> str:
        """What Claude hears of it."""
        state = self._state.now
        run = next(run_of(each.work) for each in state.asked if each.work.id == work)
        if run not in state.made:  # Before the owner can reply to it.
            self._state.change(made=[*state.made, run][-KEEPS_SHOWN:])
        try:
            return self._cards.show(
                run, card, [each.work.text for each in self._state.now.asked if isinstance(each.work, Words)]
            )
        except OSError:
            raise
        except Exception as bug:
            self._log.event(E.WORK_FAILED, error=bug)
            return NO_CARD

    def _give(self, work: str, answer: Answer) -> None:
        self._to_answer[answer.event] = Dealt(work=work, event=answer.event, answer=answer)

    # --- the end of a run ---

    def _on_end(self, asked: Asked, end: End) -> Why | None:
        self._hear()  # All that came before the end.
        self.questions.on_end(asked.work.id)
        self._agent.traces.forget(end.corrected or ())
        self._ends[asked.work.id] = end
        return WHY.get(end.why) if end.why else None  # What was written until a stop is an answer too.

    def _answered(self, asked: Asked, log: Log, end: End) -> Instead[Asked]:
        log.event(E.AGENT_ANSWERED, seconds=end.seconds, steps=end.steps, cost=end.cost)
        return self._told(asked, end, log)

    def _again(self, asked: Asked, failures: int, at: int) -> Instead[Asked]:
        """No run can succeed now, so the same words wait, and the owner hears of it from `HealthAlert`."""
        new = asked.with_new(work=anew(asked.work))
        return Instead(new, {"try_at": at}, self._changes(asked, self._ends[asked.work.id]))

    def _told(self, asked: Asked, end: End, log: Log) -> Instead[Asked]:
        """It is over, and the owner gets the answer, or hears why there is none."""
        links = self._links(end.links)
        if _is_anew(asked, end):
            text = _fresh(self._count_waiting())
        elif self._will_be_cleared(asked):
            text = ""
        else:
            unseen = problems(self._unseen(asked.work.id), self._chats)
            text = "\n\n".join(filter(None, (links.check(self._text_of(end)), unseen)))
        if links.broken:
            log.event(E.LINK_BROKEN, count=links.broken)
        return Instead(late=self._changes(asked, end, text))

    def _changes(self, asked: Asked, end: End, text: str = "") -> Callable[[], Mapping[str, object]]:
        """What else is stored with an end. All that depends on the end is worked out now: a bug in that ends the answer. While
        it is stored, the same bug would come again after each start."""
        is_anew = _is_anew(asked, end)
        # The message of `/clear` goes, so nothing hangs on it.
        to_show = [ToShow(text=each, question=0 if is_anew else asked.question) for each in _pieces(text)]
        links = [*links_in(asked.work.text if isinstance(asked.work, Words) else ""), *end.links]

        def late() -> Mapping[str, object]:
            """After a full disk, the owner can have typed more since the end came."""
            state = self._state.now
            if is_anew:  # First, so that a stop right after it only does it again.
                self._bot_chat.clear(asked.question)
            return {
                "dealt": [each for each in state.dealt if each.work != asked.work.id],
                "to_show": to_show if is_anew else [*state.to_show, *to_show],
                "reads": self._reads(asked, end),
                "made": [] if is_anew else state.made,
                "links": [] if is_anew else self._with_links(links),
            }

        return late

    def _write(self, asked: Sequence[Asked], **others: object) -> None:
        """For `Kept`."""
        over = {each.work.id for each in self._state.now.asked} - {each.work.id for each in asked}
        self._keep(self._queue.with_asked(asked), **others)
        for work in over:
            self.preview.end(work)
            self._not_seen.pop(work, None)
            self._ends.pop(work, None)

    def _reads(self, asked: Asked, end: End) -> list[str]:
        """The chats whose words the conversation can know after this end."""
        state = self._state.now
        found, made = {*state.reads}, state.made
        if _is_anew(asked, end):
            found, made = set(), []
        elif isinstance(asked.work, Words) and not end.answered_with:
            found |= read(end.trace)
            # Ends can come in another order after a restart. Nobody knows yet what the ones before this one read.
            found |= {ALL} if state.asked and state.asked[0].work.id != asked.work.id else set()
        for each in state.asked:  # Of all, because words can be taken into the answer to others.
            card = each.card
            if card and card.run not in made:  # One of an earlier conversation can have words of any chat.
                found.add(str(card.chat) if card.as_of else ALL)
            if each.quotes:
                found.add(ALL)
        return sorted(found)

    def _unseen(self, work: str) -> list[tuple[int, File | None, NotOpened]]:
        """What Claude couldn't see for this answer."""
        return [
            (
                each.chat,
                self._files.file(each.chat, each.message),
                NotOpened(each.why) if each.why in {*NotOpened} else NotOpened.FAILED,
            )
            for each in self._not_seen.get(work, [])
        ]

    @property
    def _is_clearing(self) -> bool:
        """A `/clear` waits. What came now would be below it, and so stay in the empty chat."""
        return any(isinstance(each.work, NewConversation) for each in self._state.now.asked)

    def _will_be_cleared(self, asked: Asked) -> bool:
        """If the owner typed `/clear` after this. Its answer would only come to go again, or stay in the empty chat."""
        return any(
            isinstance(each.work, NewConversation) and each.question > asked.question for each in self._state.now.asked
        )

    def _text_of(self, end: End) -> str:
        """Empty if there is nothing to say: it is in the answer to what they typed before, or they stopped it."""
        if end.answered_with or (end.why is Reason.STOPPED and not end.text):
            return ""
        instead = {Reason.DECLINED: DECLINED, Reason.FAILED: FAILED, Reason.PROXY_REFUSED: PROXY_REFUSED}
        return end.text or (instead.get(end.why, "") if end.why else NOTHING)

    def _on_away(self, asked: Asked) -> None:
        self._hear()  # What came before it went.
        self._on(Lost(asked.work.id))
        self.preview.end(asked.work.id)
        self._not_seen.pop(asked.work.id, None)

    # --- what the owner sees ---

    def show_waiting(self) -> None:
        self._hear()
        self._show_away()
        while (waiting := self._state.now.to_show) and not self._is_clearing:
            each, message = waiting[0], REFUSED
            if each.sticker:
                if self._clock() < self._sticker_at:
                    break
                self._sticker_at = self._clock() + STICKER_EVERY
                message = self._bot_chat.show_sticker(each.sticker)
            if message == REFUSED:
                message = self._bot_chat.tell(plain(each.text), reply_to=each.question)
            if message == REFUSED:
                self._log.event(E.MESSAGE_REFUSED)
            self._state.change(to_show=waiting[1:], shown=self._with_shown(message))
        self.questions.show_waiting()
        now = self._clock()
        if self._streams.taken and not self.questions.asked and now - self._typing_at >= TYPING:
            self._typing_at = now
            self._bot_chat.show_typing()

    def show_preview(self) -> None:
        """Not while a question waits: the answer doesn't grow then, and a preview would stand below the question."""
        if not self.questions.asked:
            self.preview.show()

    def _show_away(self) -> None:
        away_for, told = self._agent.away_for, self._state.now.told_away
        if away_for is not None and away_for >= AWAY_AFTER and not told:
            self._bot_chat.put(AWAY, IS_AWAY, sound=bool(self._state.now.asked) or not is_night(self._clock()))
            self._state.change(told_away=True)
            self._log.event(E.AGENT_AWAY)
        elif told and self._agent.has_memory:
            self._bot_chat.empty(AWAY)
            self._state.change(told_away=False)
            self._log.event(E.AGENT_BACK)


def _is_anew(asked: Asked, end: End) -> bool:
    """From here on, the conversation knows nothing of before."""
    return isinstance(asked.work, NewConversation) and end.why is None


def _fresh(waiting: int) -> str:
    """All that is left in the bot chat after `/clear`."""
    if not waiting:
        return FRESH
    return f"{FRESH} {waiting} {'chat still waits' if waiting == 1 else 'chats still wait'}: /inbox"


def _pieces(text: str) -> list[str]:
    """What fits in one message each. It ends at an empty line if there is one, or else at a line or a space."""
    pieces, text = list[str](), text.strip()
    while units(text) > MOST_UNITS:
        room = text[:MOST_UNITS]
        while units(room) > MOST_UNITS:
            room = room[: -(units(room) - MOST_UNITS + 1) // 2]
        ends = (room.rfind(between) for between in ("\n\n", "\n", " "))
        at = next((end for end in ends if end > len(room) // 2), len(room))
        pieces.append(text[:at].rstrip())
        text = text[at:].strip()
    return [*pieces, text] if text else pieces
