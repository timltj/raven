"""The welcome: it leads a new owner from the pairing to their first draft, in three steps.

It is one message. It comes again when a step is done, and goes when the first draft that can be sent is there. Only a
pairing starts it. What the owner has seen is on the disk, and the rest follows from the connection, so a stop loses no
step.
"""

from collections.abc import Callable

from raven.core.app_state import AppState, Step
from raven.core.clock import is_night
from raven.core.events import Button
from raven.telegram.access import IS_OFF
from raven.telegram.bot_chat import CONNECTION, MENU, BotChat
from raven.telegram.rich_text import RichText, bold, lines, paragraphs, struck, title

WHAT_I_DO = "I read your chats and draft replies in your style. Nothing goes out until you tap Send."
STEPS = ("1. Pair your account", "2. Connect me to your chats", "3. Get your first draft")
# The number of the open step, and what to do there.
OPEN = {
    Step.CONNECT: (
        2,
        "In Telegram, open Settings, then Chat Automation. Add this bot, choose your chats, and allow it to reply.",
    ),
    Step.RIGHT: (
        2,
        "I'm connected, but I can't reply for you yet. In Settings, under Chat Automation, allow this bot to reply.",
    ),
    Step.DRAFT: (
        3,
        """When someone writes to you and needs a reply, a draft comes here.
Try it now: tell me something about yourself, such as "I don't eat meat".""",
    ),
}
NO_RIGHT = lines(
    title("I can't reply for you"),
    "In Telegram, open Settings, then Chat Automation, and allow this bot to reply. Until then, my drafts have no Send.",
)


class Welcome:
    def __init__(
        self,
        name: str,
        app: AppState,
        has_draft: Callable[[], bool],
        bot_chat: BotChat,
        clock: Callable[[], float],
    ) -> None:
        """`name` is what the owner is called. `has_draft` says if their first draft is there."""
        self._name = name
        self._app = app
        self._has_draft = has_draft
        self._bot_chat = bot_chat
        self._clock = clock

    def show_waiting(self) -> None:
        """Show the next step once the one before it is done, or end with the first draft."""
        self.end_if_drafted()
        if (shown := self._app.now.welcome) not in (None, self._step()):
            self._put(sound=shown is Step.NONE or not is_night(self._clock()))  # First, they have just paired.

    def end_if_drafted(self) -> None:
        """Also at the start of each turn, before an update can take that draft away: the app may have stopped right after
        it was shown."""
        if self._app.now.welcome is not None and self._has_draft():
            self._bot_chat.empty(CONNECTION)
            self._app.change(welcome=None)

    def show(self) -> None:
        """The owner typed `/start`."""
        if self._app.now.welcome is not None:
            self._put(sound=True)
        else:
            self._bot_chat.put(MENU, self._is_ready(), [[("Help", Button.HELP.value)]])

    def _put(self, sound: bool) -> None:
        step = self._step()
        number, what_to_do = OPEN[step]
        done = lines(*map(struck, STEPS[: number - 1]))
        steps = lines(done, bold(STEPS[number - 1]), what_to_do, *STEPS[number:])
        hello = lines(title(f"Hi {self._name}, I'm Raven."), WHAT_I_DO)
        self._bot_chat.put(CONNECTION, paragraphs(hello, steps), sound=sound)
        self._app.change(welcome=step)

    def _step(self) -> Step:
        """What the owner has to do now."""
        connection = self._app.now.connection
        if connection is None or not connection.is_enabled:
            return Step.CONNECT
        return Step.DRAFT if connection.can_reply else Step.RIGHT

    def _is_ready(self) -> RichText:
        """For an owner who is set up: that all is ready, or what is missing."""
        if (step := self._step()) is not Step.DRAFT:
            return IS_OFF if step is Step.CONNECT else NO_RIGHT
        return lines(
            title(f"You're all set, {self._name}"),
            "When someone writes to you and needs a reply, a draft comes here.",
        )
