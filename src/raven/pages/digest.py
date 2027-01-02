"""The digest: one message each day, such as in the evening, with who waits and which chats have new memories. It waits
for a quiet moment in the bot chat, and needs no Claude."""

from collections.abc import Callable
from datetime import timedelta

from raven.chats.store import ChatStore
from raven.core import events as E
from raven.core.app_state import AppState
from raven.core.clock import MINUTE, is_night, local
from raven.core.log import Log
from raven.telegram.bot_chat import DIGEST, BotChat
from raven.telegram.rich_text import RichText, bold, lines, paragraphs, title, units

QUIET = 10 * MINUTE  # Since the owner last sent or tapped something. Else the digest would cut in.
ROOM = 900  # For the names of the chats with new memories.


class Digest:
    def __init__(
        self,
        app: AppState,
        chats: ChatStore,
        changed_since: Callable[[float], list[int]],
        waiting: Callable[[], RichText],
        bot_chat: BotChat,
        clock: Callable[[], float],
        log: Log,
        hour: int | None,
    ) -> None:
        """`changed_since` gives the chats whose memory has changed after a time, and `waiting` who waits, or nothing.
        `hour` is when the digest comes. Without one, there is none."""
        self._hour = hour
        self._app = app
        self._chats = chats
        self._changed_since = changed_since
        self._waiting = waiting
        self._bot_chat = bot_chat
        self._clock = clock
        self._log = log

    def tell(self) -> None:
        """Tell the digest if it is time, in place of the last one. If there is nothing to say, that one just goes. If the
        host was off or the owner wasn't quiet until midnight, it comes after the night."""
        if self._hour is None:
            self._bot_chat.empty(DIGEST)
            return
        now, last = int(self._clock()), self._app.now.digest_at
        today = local(now).replace(hour=0, minute=0, second=0)
        is_late = local(now).hour < self._hour  # Then it is the one of yesterday, if that one was missed.
        if local(last).date() >= (today - timedelta(days=is_late)).date():
            return
        if is_late and (last == 0 or is_night(now)):  # A new Raven has missed none.
            return
        if now - self._app.now.owner_at < QUIET:
            return
        new = self._changed_since(self._app.now.digest_at)
        if text := paragraphs(self._waiting(), self._remembered(new)):
            self._bot_chat.put(DIGEST, paragraphs(title("Today"), text), sound=not is_night(now))
        else:
            self._bot_chat.empty(DIGEST)
        self._app.change(digest_at=int(today.timestamp()) - 1 if is_late else now)  # So today's still comes.
        self._log.event(E.DIGEST_TOLD, new_memories=len(new), empty=not text)

    def _remembered(self, chats: list[int]) -> RichText:
        if not chats:
            return RichText()
        names, text = self._chats.names(), ""
        for number, chat in enumerate(chats):
            if units(text + names[chat]) > ROOM:
                text += f" and {len(chats) - number} more"
                break
            text += f"{', ' if number else ''}{names[chat]}"
        return lines(bold("New in my memory"), text)
