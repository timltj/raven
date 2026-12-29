"""One message when no run of Claude can succeed, such as at the plan limit. It goes when Claude works again. Until then
it comes again each day, because Telegram's auto-delete can have taken it."""

from collections.abc import Callable

from raven.agent.health import STOPS_ALL, Health
from raven.core import events as E
from raven.core.app_state import AppState
from raven.core.clock import DAY
from raven.core.log import Log
from raven.telegram.bot_chat import TROUBLE, BotChat


class HealthAlert:
    def __init__(self, app: AppState, health: Health, bot_chat: BotChat, clock: Callable[[], float], log: Log) -> None:
        self._app = app
        self._health = health
        self._bot_chat = bot_chat
        self._clock = clock
        self._log = log

    def tell(self, sound: bool) -> None:
        """Say what is new. What the owner knows is on the disk, so a restart doesn't say it again."""
        problem, told, now = self._health.problem, self._app.now.trouble, int(self._clock())
        if problem and (problem.value != told or now - self._app.now.trouble_at >= DAY):
            self._bot_chat.put(TROUBLE, STOPS_ALL[problem].told, sound=sound)
            self._app.change(trouble=problem.value, trouble_at=now)
            self._log.event(E.TROUBLE_TOLD, why=problem)
        elif told and problem is None and self._health.is_known:
            self._bot_chat.empty(TROUBLE)
            self._app.change(trouble="")
            self._log.event(E.TROUBLE_OVER)
