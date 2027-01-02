"""The app: Telegram updates and a clock go in, Telegram calls and log events come out.

Start to read at `Bot.step`, which is one turn of the loop. `connect` makes all parts, gives a feature what it needs of
another one, and says who answers each button, command and reply.
"""

import threading
from collections.abc import Callable
from concurrent.futures import Future
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from raven.agent.attachments import AT_ONCE as FILES_AT_ONCE
from raven.agent.attachments import AgentFiles
from raven.agent.client import AgentClient
from raven.agent.health import Health
from raven.agent.history import History
from raven.agent.scheduler import RunBeside, Scheduler, run_in_thread
from raven.agent.traces.deletion import Deletion
from raven.agent.traces.trace_log import Mlflow, TraceLog
from raven.agent.traces.traces import Traces
from raven.agent.work_requests import AgentLink, Over
from raven.cards.agent_cards import AgentCards, what_became
from raven.cards.cards import Cards
from raven.cards.draft_requests import AT_ONCE as SIDE_SESSIONS
from raven.cards.draft_requests import DraftRequests
from raven.cards.inbox import Inbox
from raven.cards.outcomes import Became, Outcomes
from raven.cards.replies import Replies
from raven.cards.send import Send
from raven.cards.send_permission import SendPermission
from raven.chats.imported_attachments import WithImported
from raven.chats.owner_profile import OwnerProfile
from raven.chats.store import ChatStore
from raven.conversation.conversation import AT_ONCE, Conversation, ConversationState
from raven.core import events as E
from raven.core.app_state import AppState, LastError
from raven.core.clock import is_night, set_clock
from raven.core.events import Button, Event
from raven.core.log import Log
from raven.core.storage import StateFile
from raven.memory.corrections import Corrections
from raven.memory.learning import AgentLearning
from raven.memory.migration import delete_old, known
from raven.memory.page import MemoryPage
from raven.message_handler import MessageHandler
from raven.pages.digest import Digest
from raven.pages.health_alert import HealthAlert
from raven.pages.help import Chosen, Help
from raven.pages.settings_page import SettingsPage
from raven.pages.status import Status
from raven.pages.welcome import Welcome
from raven.polling import POLL_SECONDS, Polling
from raven.settings import Settings
from raven.stickers.descriptions import StickerDescriptions
from raven.stickers.news import StickerNews
from raven.stickers.page import StickerPage
from raven.stickers.stickers import Stickers
from raven.telegram.access import Access
from raven.telegram.api import Gateway, Telegram
from raven.telegram.bot_chat import MENU, BotChat
from raven.telegram.description import Description
from raven.telegram.menu import Menu

CORRECTIONS = 10  # At once. The agent does only a few side by side, and the others wait there.


class Bot:
    """The one loop. It reads updates, answers the owner, and starts and finishes the work that Claude does beside
    it."""

    def __init__(
        self,
        settings: Settings,
        telegram: Telegram,
        client: AgentClient,
        data: Path,
        me: Path,
        clock: Callable[[], float],
        write: Callable[[str], object],
        say: Callable[[str], object],
        run_beside: RunBeside = run_in_thread,
        mlflow: Mlflow | None = None,
    ) -> None:
        """`write` gets each line of the log, and `say` only the pairing code. Without `mlflow`, there are no traces."""
        set_clock(settings.time_zone, settings.night)
        self.parts = connect(settings, telegram, client, data, me, clock, write, say, run_beside, mlflow)
        self.log = self.parts.log
        self._clock = clock
        self._is_new = True  # Until the first step that has read all updates.
        self.log.event(E.APP_STARTED)

    def step(self) -> None:
        """One turn of the loop. Nothing else happens while there are messages left to read: a newer one can make an
        answer or a tap wrong. An error from Telegram or the disk ends the step, and the next one does the rest."""
        parts = self.parts
        parts.send.recover()
        parts.welcome.end_if_drafted()
        parts.description.set_up()
        if not parts.updates.read(self._can_wait()) or parts.app.now.owner is None:
            return
        if self._is_new:
            parts.replies.look_at_start()
            self._is_new = False
        parts.trace_log.tell()
        parts.scheduler.finish_ready()
        parts.history.write()  # Before the agent starts to read it.
        parts.scheduler.start_due()
        parts.cards.show_waiting()
        parts.welcome.show_waiting()
        parts.conversation.show_waiting()
        parts.sticker_news.show_waiting()
        parts.access.tell()
        parts.trouble.tell(sound=not is_night(self._clock()))
        parts.digest.tell()
        parts.menu.set_up()
        parts.stickers.learn_titles()
        parts.conversation.show_preview()  # After all messages, because each one takes it away.
        parts.bot_chat.tidy()

    def _can_wait(self) -> float:
        """For how many seconds there is nothing to do, if no update comes and nothing beside the loop is done."""
        if self.parts.scheduler.busy:
            return 0.5  # Claude can wait for the bot, and the preview of an answer grows.
        due = self.parts.scheduler.next_due() if self.parts.app.now.owner else None
        # Never 0. Else work that is due and can't start would keep the loop busy.
        return POLL_SECONDS if due is None else max(0.1, min(POLL_SECONDS, due - self._clock()))


@dataclass(frozen=True)
class Parts:
    """The parts that the loop calls. The others only answer taps and typed words."""

    app: AppState
    log: Log
    bot_chat: BotChat
    access: Access
    updates: Polling
    history: History
    conversation: Conversation
    cards: Cards
    menu: Menu
    health: Health
    replies: Replies
    send: Send
    scheduler: Scheduler
    trace_log: TraceLog
    trouble: HealthAlert
    stickers: Stickers
    sticker_news: StickerNews
    digest: Digest
    welcome: Welcome
    description: Description


def connect(
    settings: Settings,
    telegram: Telegram,
    client: AgentClient,
    data: Path,
    me: Path,
    clock: Callable[[], float],
    write: Callable[[str], object],
    say: Callable[[str], object],
    run_beside: RunBeside,
    mlflow: Mlflow | None,
) -> Parts:
    """Make the parts from the bottom to the top. Without `mlflow`, there are no traces."""
    app = AppState(data)
    wake = threading.Event()  # Something beside the loop is done.

    def beside(work: Callable[[], Any]) -> Future[Any]:
        future = run_beside(work)
        future.add_done_callback(lambda _: wake.set())
        return future

    def keep_error(event: Event) -> None:
        try:
            app.change(last_error=LastError(code=event.code, name=event.name, at=int(clock())))
        except OSError:
            pass  # A full disk can be the error itself. Its line is in the log.

    log = Log(write, clock, app.now.secret, settings.lowest, keep_error)
    forgotten = Deletion(data / "traces.json", log.code_of, is_on=mlflow is not None)
    if forgotten.was_damaged:  # Then all traces go.
        log.event(E.FILE_DAMAGED)
    if app.was_damaged:
        log.event(E.FILE_DAMAGED)
        forgotten.everything()  # The codes of the chats are other ones now, so nobody would find their traces.
    if mlflow:
        mlflow.obey(forgotten)
    gateway = Gateway(telegram, lambda: app.now.owner, log)

    bot_chat = BotChat(gateway, app, log)
    access = Access(gateway, app, bot_chat, clock, log, say)

    chats = ChatStore(data, app, settings.messages_kept, log)
    stickers = Stickers(data, chats, gateway, forgotten, clock, log)
    history = History(data, chats, lambda: stickers.all().listed)
    shared = OwnerProfile(data, me, log)

    health = Health(clock, mlflow) if mlflow else Health(clock)
    traces = Traces(mlflow, forgotten, log.code_of)
    can_send = SendPermission(app, chats, clock)

    def card_is_gone(chat: int, became: Became) -> None:
        conversation.hear(what_became(chat, became))

    outcomes = Outcomes(chats, mlflow, card_is_gone)
    cards = Cards(app, chats, can_send, bot_chat, outcomes, log)

    # The agent has these files of the bot: what is asked of it, and what came back.
    folder = data / "agent"
    files = AgentFiles(
        folder, client, chats, WithImported(chats.root, gateway.download), clock, log, lambda: stickers.all().files
    )
    talk = StateFile(folder / "state.json", ConversationState())
    agent = AgentLink(
        client,
        lambda: known(chats, shared),
        lambda: delete_old(data, chats),
        Over(lambda: talk.now.over, lambda over: talk.change(over=over)),
        health,
        traces,
        clock,
        log,
    )
    at_agent = DraftRequests(folder, agent, files, chats, shared)
    replies = Replies(app, chats, stickers, cards, outcomes, clock, log, settings.wait, at_agent)
    send = Send(gateway, app, chats, cards, replies, can_send, outcomes, log)
    of_chats = AgentCards(chats, cards, replies, can_send, shared, log)
    conversation = Conversation(
        folder, talk, agent, chats, shared, bot_chat, of_chats, files, stickers, lambda: inbox.count()
    )
    corrections = Corrections(folder, agent, conversation, chats, bot_chat, forgotten, settings.wait)
    learning = AgentLearning(folder, agent, chats, settings.digest_at)
    sticker_looks = StickerDescriptions(agent, stickers, files, chats.scrub_for_all)
    memory = MemoryPage(client, chats, bot_chat, clock)

    scheduler = Scheduler(
        [
            (agent, 2),
            (conversation, AT_ONCE),
            (files, FILES_AT_ONCE),
            (memory, 1),
            (corrections, CORRECTIONS),
            (replies, SIDE_SESSIONS),
            # The owner doesn't wait for these.
            (learning, 1),
            (sticker_looks, 1),
        ],
        beside,
        log,
    )
    inbox = Inbox(chats, cards, bot_chat, clock)
    status = Status(app, client, chats, inbox.count, bot_chat, access, health, mlflow, clock, log)
    chosen = Chosen(settings.digest_at, settings.night, settings.messages_kept)
    help_page = Help(chosen, bot_chat)
    incoming = MessageHandler(chats, stickers, corrections, replies, forgotten, app, log)

    welcome = Welcome(settings.name, app, cards.is_explained, bot_chat, clock)
    sticker_news = StickerNews(stickers, bot_chat, clock)
    sticker_page = StickerPage(stickers, sticker_looks, sticker_news, bot_chat)
    settings_page = SettingsPage(client, bot_chat, conversation.try_now)

    def on_text(own: int, text: str) -> None:
        conversation.on_typed(own, text, news=memory.news())

    def on_reply(replied: dict[str, Any], own: int, text: str) -> None:
        is_page = bot_chat.is_in(MENU, replied["message_id"])
        conversation.on_reply(replied, own, text, memory.news() if is_page else ())

    def on_sticker(own: int, sticker: dict[str, Any]) -> None:
        sticker_news.on_sticker(own, sticker)
        sticker_looks.look_now()

    bot_chat.connect(
        buttons={
            Button.CHANGE: cards.on_change,
            Button.SEND: send.on_send,
            Button.COPY: cards.on_copy,
            Button.DISMISS: cards.on_dismiss,
            Button.MEMORY: memory.on_open,
            Button.PEOPLE: memory.on_list,
            Button.INBOX: inbox.on_page,
            Button.CARD: inbox.on_card,
            Button.PACKS: sticker_page.on_list,
            Button.PACK: sticker_page.on_open,
            Button.REMOVE: sticker_page.on_ask,
            Button.REMOVE_YES: sticker_page.on_remove,
            Button.HELP: help_page.on_open,
            Button.STATUS: status.on_open,
            Button.DETAILS: status.on_details,
            Button.ANSWER: conversation.questions.on_tap,
            Button.SETTINGS: settings_page.on_open,
            Button.CHOOSE: settings_page.on_choose,
            Button.HERE: lambda values, message: "",
        },
        commands={
            "start": welcome.show,
            "inbox": inbox.show,
            "memory": memory.show,
            "stickers": sticker_page.show,
            "status": status.show,
            "help": help_page.show,
            "settings": settings_page.show,
        },
        on_reply=on_reply,
        on_text=on_text,
        on_file=conversation.on_file,
        on_sticker=on_sticker,
        stored={"clear": conversation.on_clear},
        on_stop=conversation.on_stop,
    )
    return Parts(
        app=app,
        log=log,
        bot_chat=bot_chat,
        access=access,
        updates=Polling(gateway, app, access, incoming, bot_chat, clock, log, beside, wake),
        history=history,
        conversation=conversation,
        cards=cards,
        menu=Menu(gateway, app, clock, log),
        health=health,
        replies=replies,
        send=send,
        scheduler=scheduler,
        trace_log=TraceLog(forgotten, mlflow, log),
        trouble=HealthAlert(app, health, bot_chat, clock, log),
        stickers=stickers,
        sticker_news=sticker_news,
        digest=Digest(app, chats, learning.changed_since, inbox.text, bot_chat, clock, log, settings.digest_at),
        welcome=welcome,
        description=Description(gateway, app, clock, log),
    )
