"""What Claude asks the owner in the conversation, one message with buttons for each question.

What the owner types while a question waits is its answer. All of it is on the disk, so a question can wait for days, and
after a restart its buttons still work. If the agent stopped meanwhile, nobody waits for the answer, and the message says so.
What the owner typed as an answer then goes to the conversation, like all other words.
"""

from collections.abc import Callable
from pathlib import Path

from raven.core import events as E
from raven.core.events import Button
from raven.core.log import Log
from raven.core.storage import Record, StateFile
from raven.telegram.bot_chat import OLD_BUTTON, REFUSED, BotChat, Buttons
from raven.telegram.links import break_links
from raven.telegram.rich_text import RichText, bold, lines, title
from raven_interface.events import Asked, Question
from raven_interface.work import Answer

# In signs. Telegram takes 4096 units, and a sign has two at most.
MOST, MOST_QUESTION, MOST_ABOUT, MOST_LABEL = 2000, 1000, 150, 60

DONE = "done"
OVER = "This question no longer counts."
CHOOSE = "Choose something first, or type your answer."
NOT_SHOWN = "(The question couldn't be shown to the owner.)"


class Typed(Record):
    """An answer that the owner typed."""

    message: int
    at: int
    text: str
    question: str


class Waiting(Record):
    """One call of Claude, with up to four questions. It goes with the end of its work, or when nobody waits for the answers
    any more. Until then, a stop of the agent can lose them."""

    id: str
    work: str
    reply_to: int  # What the owner typed.
    questions: list[Asked]
    answers: list[str] = []  # To the first ones.
    shown: int = 0  # How many of the questions the owner has seen.
    message: int = 0  # The one with the last of them.
    chosen: list[int] = []  # In the question that is asked now, if it takes several.
    typed: list[Typed] = []
    is_given: bool = False  # The agent has the answers.
    is_ended: bool = False  # Its work is over, and nobody knows yet if the agent got the answers before that.
    is_changed: bool = False  # The buttons in the message are older than `chosen`.

    @property
    def is_answered(self) -> bool:
        return len(self.answers) == len(self.questions)

    @property
    def now(self) -> Asked:
        return self.questions[len(self.answers)]

    @property
    def is_shown(self) -> bool:
        return self.shown > len(self.answers)


class Closed(Record):
    """A message that must lose its buttons."""

    message: int
    question: str
    below: str


class QuestionsState(Record):
    waiting: list[Waiting] = []
    closed: list[Closed] = []
    last: int = 0  # The last typed answer. An update can come twice.


class Questions:
    def __init__(
        self,
        folder: Path,
        give: Callable[[str, Answer], object],
        in_vain: Callable[[Typed], object],
        bot_chat: BotChat,
        log: Log,
    ) -> None:
        """`give` brings the answer to a piece of work to the agent. After it, `on_given` is called. `in_vain` gets what the
        owner typed if Claude may not have it, and can get it twice after a stop."""
        self._give = give
        self._in_vain = in_vain
        self._bot_chat = bot_chat
        self._log = log
        self._state = StateFile(folder / "questions.json", QuestionsState())
        if self._state.was_damaged:
            log.event(E.FILE_DAMAGED)
        for each in self._state.now.waiting:
            self._give_if_answered(each)

    # --- from the agent ---

    def on_question(self, work: str, reply_to: int, question: Question) -> None:
        waiting = self._state.now.waiting
        if question.id not in {each.id for each in waiting}:  # It is, after a stop right after this write.
            new = Waiting(id=question.id, work=work, reply_to=reply_to, questions=question.questions)
            self._state.change(waiting=[*waiting, new])
            self._log.event(E.AGENT_QUESTION)

    def on_over(self, question: str) -> None:
        """Nobody waits for the answer any more, also if the owner gave one."""
        state = self._state.now
        for each in state.waiting:
            if each.id == question:
                for typed in each.typed:
                    self._in_vain(typed)
                closed = [Closed(message=each.message, question=each.questions[each.shown - 1].text, below=OVER)]
                self._state.change(
                    waiting=[one for one in state.waiting if one is not each],
                    closed=[*state.closed, *(closed if each.message and not each.is_given else [])],
                )

    def on_end(self, work: str) -> None:
        """The answer to what the owner typed is here."""
        for each in self._state.now.waiting:
            if each.work == work and not each.is_answered:
                self.on_over(each.id)
        if any(each.work == work for each in self._state.now.waiting):
            left = [each for each in self._state.now.waiting if each.work != work or not each.is_given]
            self._state.change(waiting=[each.with_new(is_ended=True) if each.work == work else each for each in left])

    @property
    def works(self) -> list[str]:
        """The work with a question that still counts, or whose answers the agent may not have."""
        return [each.work for each in self._state.now.waiting]

    # --- from the owner ---

    @property
    def asked(self) -> Waiting | None:
        """The one that the owner sees and has to answer."""
        waiting = next((each for each in self._state.now.waiting if not each.is_answered), None)
        return waiting if waiting and waiting.is_shown else None

    def on_typed(self, own: int, text: str, at: int) -> bool:
        """False if it isn't an answer."""
        if own <= self._state.now.last:
            return True
        if not (waiting := self.asked):
            return False
        self._answer(waiting, text, Typed(message=own, at=at, text=text, question=waiting.now.text))
        return True

    def on_tap(self, values: list[str], message: int) -> str:
        waiting = self.asked
        if not waiting or waiting.message != message:
            return OLD_BUTTON
        choices, several = waiting.now.choices, waiting.now.several
        if values == [DONE]:
            if not waiting.chosen:
                return CHOOSE
            self._answer(waiting, ", ".join(choices[each].label for each in waiting.chosen))
        elif several:
            chosen = sorted({*waiting.chosen} ^ {int(values[0])})
            self._change(waiting, chosen=chosen, is_changed=True)
        else:
            self._answer(waiting, choices[int(values[0])].label)
        return ""

    def _answer(self, waiting: Waiting, text: str, typed: Typed | None = None) -> None:
        state = self._state.now
        closed = Closed(message=waiting.message, question=waiting.now.text, below=f"Your answer: {text}")
        self._change(
            waiting,
            {"closed": [*state.closed, closed], "last": typed.message if typed else state.last},
            answers=[*waiting.answers, text],
            typed=[*waiting.typed, *([typed] if typed else [])],
            chosen=[],
            is_changed=False,
        )

    def _change(self, waiting: Waiting, also: dict[str, object] | None = None, **values: object) -> None:
        new = waiting.with_new(**values)
        self._state.change(
            waiting=[new if each is waiting else each for each in self._state.now.waiting], **(also or {})
        )
        self._give_if_answered(new)

    # --- the answers on their way to the agent ---

    def _give_if_answered(self, waiting: Waiting) -> None:
        if waiting.is_answered and not waiting.is_given:
            texts = [each.text for each in waiting.questions]
            answers = dict(zip(texts, waiting.answers, strict=True))
            self._give(waiting.work, Answer(event=waiting.id, answers=answers))

    def on_given(self, event: str, counts: bool) -> None:
        """`counts` is False if nobody waited for it any more. The event can also be something else than a question."""
        if not counts:
            self.on_over(event)
            return
        for each in self._state.now.waiting:
            if each.id == event:
                others = [one for one in self._state.now.waiting if one is not each]
                self._state.change(waiting=others if each.is_ended else [*others, each.with_new(is_given=True)])

    # --- what the owner sees ---

    def show_waiting(self) -> None:
        while closed := self._state.now.closed:
            each = closed[0]
            self._bot_chat.edit(each.message, _closed(each), ())
            self._state.change(closed=closed[1:])
        waiting = next((each for each in self._state.now.waiting if not each.is_answered), None)
        if waiting and waiting.is_changed:
            self._bot_chat.edit(waiting.message, _text(waiting.now), _buttons(waiting))
            self._change(waiting, is_changed=False)
        elif waiting and not waiting.is_shown:
            message = self._bot_chat.tell(_text(waiting.now), _buttons(waiting), reply_to=waiting.reply_to)
            if message == REFUSED:  # Claude mustn't wait for an answer that can't come.
                self._log.event(E.MESSAGE_REFUSED)
                self._change(waiting, answers=[*waiting.answers, NOT_SHOWN], shown=waiting.shown + 1, message=0)
            else:
                self._change(waiting, shown=waiting.shown + 1, message=message)


def _text(asked: Asked) -> RichText:
    about = [
        bold(_short(each.label, MOST_ABOUT)) + (f": {_short(each.description, MOST_ABOUT)}" if each.description else "")
        for each in asked.choices
        if each.description or len(each.label) > MOST_LABEL
    ]
    return lines(title(_short(asked.text, MOST_QUESTION)), *about).cut(0, MOST)


def _closed(closed: Closed) -> RichText:
    return lines(title(_short(closed.question, MOST_QUESTION)), break_links(closed.below)).cut(0, MOST)


def _short(text: str, most: int) -> str:
    """Claude wrote it, so no link in it can open. They are broken last, because a cut can make a new one."""
    return break_links(text[:most])


def _buttons(waiting: Waiting) -> Buttons:
    rows = [
        [(("• " if at in waiting.chosen else "") + each.label[:MOST_LABEL], f"{Button.ANSWER}:{at}")]
        for at, each in enumerate(waiting.now.choices)
    ]
    return [*rows, [("Done", f"{Button.ANSWER}:{DONE}")]] if waiting.now.several else rows
