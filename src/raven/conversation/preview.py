"""What the owner sees of an answer while the agent writes it: first the thinking, then the text as it grows, and a button
that stops it.

It is Telegram's own preview (`sendMessageDraft`) and no message. It goes when the bot sends one, and by itself after 30
seconds. So nothing of it can stay, also after a crash, and the answer never needs it: that comes from the `End` alone.
"""

import re
from collections.abc import Callable
from dataclasses import dataclass
from typing import Protocol

from raven.telegram.api import TelegramError
from raven.telegram.links import break_links
from raven.telegram.rich_text import RichText, italic, plain
from raven_interface.events import Event, Taken, Text, Thinking

EVERY = 1  # Seconds between two of them.
AGAIN = 10  # Seconds, until the same one is shown once more, because Telegram takes it away after 30.
SLOW = 0.5  # Seconds for one call. The loop stands still in it, and an answer could wait.
PAUSE = 30  # Seconds without a preview after an error, such as too many calls, or a slow call.
# Signs, from the end. With the spaces in broken links, each one is at most two units for Telegram, which takes 4096.
LONGEST = 2000
LONGEST_THOUGHT = 300
# What Telegram also makes a link of: a user, a command and a topic.
CAN_BE_TAPPED = re.compile(r"(?<![\w/<>])([@/#])(?=\w)")


class Show(Protocol):
    """`BotChat.show_live`."""

    def __call__(self, number: int, text: RichText, can_stop: bool, keep_on_stop: bool) -> object: ...


@dataclass
class _Answer:
    question: int  # The message of the owner. It is also the number of the preview, so it is the same after a restart.
    thought: str = ""
    text: str = ""
    is_stopped: bool = False


class Preview:
    def __init__(self, show: Show, sent: Callable[[], int], clock: Callable[[], float]) -> None:
        """`sent` says how many messages the bot has sent to the owner. Each one takes the preview away."""
        self._show = show
        self._sent = sent
        self._clock = clock
        self._answers: dict[str, _Answer] = {}  # By the id of their work, the oldest first.
        self._shown: tuple[int, RichText, int] | None = None
        self._shown_at = 0.0
        self._try_at = 0.0

    def hear(self, work: str, question: int, event: Event) -> None:
        if isinstance(event, Taken):  # The stream begins, maybe once more.
            self._answers[work] = _Answer(question)
        elif answer := self._answers.get(work):
            if isinstance(event, Text):
                answer.text += event.text
            elif isinstance(event, Thinking):
                answer.thought += event.text

    def stop(self, work: str) -> None:
        """The owner stopped it, so nothing new of it comes."""
        if answer := self._answers.get(work):
            answer.is_stopped = True

    def end(self, work: str) -> None:
        self._answers.pop(work, None)

    def show(self) -> None:
        """Only the oldest one, because the agent writes one answer after the other."""
        answer, now = next(iter(self._answers.values()), None), self._clock()
        if answer is None or answer.is_stopped or now < self._try_at:
            return
        # Without a thought, also because `/settings` says so, the text is empty, and Telegram writes "Thinking…".
        thought = _harmless(" ".join(answer.thought.split()), LONGEST_THOUGHT)
        text = plain(_harmless(answer.text, LONGEST)) or italic(thought)
        shown = (answer.question, text, self._sent())
        if shown == self._shown and now - self._shown_at < AGAIN:
            return
        try:
            # What is written stays on the screen after a stop, until the message with it comes.
            self._show(answer.question, text, can_stop=True, keep_on_stop=bool(answer.text))
            self._shown, failed = shown, False
        except TelegramError:
            failed = True
        self._shown_at = self._clock()
        self._try_at = self._shown_at + (PAUSE if failed or self._shown_at - now >= SLOW else EVERY)


def _harmless(text: str, longest: int) -> str:
    """The end of it, without a link. Telegram can open a link by itself to make a picture of the page, and for a preview
    nothing turns that off. So words of a chat could leave in an address, without a tap. They are broken last, because a
    cut can make a new one. The signs that nobody can see go before, because they could hide one."""
    seen = "".join(sign for sign in text if sign.isprintable() or sign in "\n\t").strip()
    end = seen if len(seen) <= longest else "… " + seen[2 - longest :]
    return CAN_BE_TAPPED.sub(r"\1 ", break_links(end))
