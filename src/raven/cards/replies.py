"""When Claude looks at a chat for a reply, and what follows from its answer.

The other parts say what happened: `person_wrote`, `owner_wrote` or `changed`. Each of them only writes when the chat is due,
and `next_run` then starts a side session of the agent (`draft_requests.py`). The rules are in `draft_policy.py`: when that is, and if the
answer still counts. The new state is on the disk first, and what the owner sees follows from it.
"""

from collections.abc import Callable, Sequence
from collections.abc import Set as AbstractSet
from typing import Any

from raven.agent.scheduler import NextRun
from raven.cards.attachments import not_seen
from raven.cards.cards import NO_STICKER, Cards
from raven.cards.draft_policy import has_to_look, has_to_look_at_start, starts_at, why_dropped
from raven.cards.draft_requests import DraftRequests, Run
from raven.cards.new_messages import last_of_owner
from raven.cards.outcomes import Became, Outcomes
from raven.cards.proposal import Proposal
from raven.cards.reactions import as_reaction
from raven.cards.stickers import StickersOfOwner
from raven.chats.state import Card, Message
from raven.chats.store import ChatStore
from raven.core import events as E
from raven.core.app_state import AppState
from raven.core.clock import is_night
from raven.core.emoji import is_emoji
from raven.core.events import By, Dropped, Shows, Why
from raven.core.log import Log

GAVE_UP = "I tried {count} times. Please write this one yourself."
DECLINED = "Claude declined to write this one. Please write it yourself."


class Replies:
    """A `Source` of runs."""

    def __init__(
        self,
        app: AppState,
        chats: ChatStore,
        stickers: StickersOfOwner,
        cards: Cards,
        outcomes: Outcomes,
        clock: Callable[[], float],
        log: Log,
        wait: int,
        at_agent: DraftRequests,
    ) -> None:
        """`wait`: seconds from the latest message of a person to the draft. A newer message starts them again."""
        self._at_agent = at_agent
        self._outcomes = outcomes
        self._wait = wait
        self._app = app
        self._chats = chats
        self._stickers = stickers
        self._cards = cards
        self._clock = clock
        self._log = log
        self._from_start: set[int] = set()  # Chats that waited when the app started, and have no card yet.
        self._start_rang = False
        self._by_agent: set[int] = set()  # Chats that the conversation dealt with since their last run began.

    # --- what happened: call it before the messages change on the disk, so that a stop in between loses nothing ---

    def person_wrote(self, chat: int, at: int) -> None:
        """`at` is Telegram's time. The clock here can be behind it, after the computer slept."""
        self._from_start.discard(chat)
        self._make_due(chat, min(at, int(self._clock())) + self._wait)

    def owner_wrote(self, chat: int, text: str) -> None:
        """They dealt with the chat themselves."""
        card = self._chats.state(chat).card
        self._answered(chat, self._outcomes.by_hand(chat, card, text) if card else Became.OTHER_WORDS)

    def sent(self, chat: int) -> None:
        """All of the draft went out after their tap."""
        self._answered(chat, Became.SENT)

    def _answered(self, chat: int, became: Became) -> None:
        self._cards.clear(chat, became)
        self._chats.change(chat, due_at=None, maybe_sent=[])

    def app_wrote(self, chat: int, text: str) -> None:
        """Telegram reports a message that `Send` sent, and that isn't in the history: its answer never came here. So
        now it is sure that it arrived."""
        state = self._chats.state(chat)
        self._chats.change(chat, maybe_sent=[each for each in state.maybe_sent if each != text])
        if state.card and state.card.shows is Shows.DRAFT:  # Claude wrote it without knowing that.
            self._make_due(chat, int(self._clock()))

    def changed(self, chat: int) -> None:
        """Messages were edited or deleted. What else follows from that is in `memory/corrections.py`."""
        self._make_due(chat, int(self._clock()) + self._wait)

    def look_at_start(self) -> None:
        """Make each chat due that waits and that Claude hasn't looked at as it is now. Call it once after a start, when
        all updates are read: the next one can be the owner's own answer."""
        self._chats.cut()
        now = int(self._clock())
        if not self._app.now.first_start_at:
            self._app.change(first_start_at=now)
        for chat in self._chats.all():
            messages, state = self._chats.messages(chat), self._chats.state(chat)
            if has_to_look_at_start(state, messages, self._chats.version(chat), now, self._app.now.first_start_at):
                self._make_due(chat, now)
            if self._chats.state(chat).due_at is not None:
                self._from_start.add(chat)

    def gone(self, chat: int) -> None:
        """The chat is about to be deleted. Nothing about it stays in the bot chat."""
        self._at_agent.gone(chat)
        self._cards.clear(chat, Became.CHAT_GONE)

    def _make_due(self, chat: int, at: int) -> None:
        self._chats.change(chat, due_at=at, failures=0)
        self._log.event(E.REPLY_DUE, chat=chat, seconds=max(0, at - int(self._clock())))

    # --- the runs ---

    def next_due(self) -> float | None:
        chats = [chat for chat in self._chats.all() if not self._at_agent.waits(chat)]
        starts = [at for chat in chats if (at := starts_at(self._chats.state(chat))) is not None]
        return self._at_agent.due(min(starts, default=None))

    def next_run(self, busy: AbstractSet[int]) -> NextRun | None:
        now, due = self._clock(), []
        self._at_agent.tidy(busy)
        if not self._at_agent.can_ask:
            return None
        for chat in set(self._chats.all()) - busy:
            state = self._chats.state(chat)
            if (at := starts_at(state)) is None or at > now:
                continue
            messages, version = self._chats.messages(chat), self._chats.version(chat)
            if not has_to_look(state, messages, version, self._app.now.first_start_at):
                self._chats.change(chat, due_at=None)
            elif self._at_agent.can_start(chat):
                due.append((at, chat))
        if not due:
            return None
        chat = min(due)[1]
        self._by_agent.discard(chat)
        return self._at_agent.start(chat, self)

    def in_words(self, card: Card) -> list[dict[str, str | int]] | str:
        """What the owner has in front of them, for Claude."""
        parts: list[dict[str, str | int]] = [
            {
                **({"text": part} if isinstance(part, str) else {"sticker": self._stickers.in_words(part)}),
                **({"reply_to": number} if number else {}),
            }
            for part, number in card.parts
        ]
        if card.reaction:
            parts.append({"reaction": card.reaction, "react_to": card.react_to})
        return parts or card.for_owner

    def finish(self, run: Run, answer: Proposal) -> bool:
        if why := self._why_dropped(run):
            if answer.shows is Shows.DRAFT and why is not Dropped.CHAT_GONE:  # Its traces are gone too.
                self._outcomes.never_shown(run.log.run_id)
            return True
        if answer.shows is None:
            run.log.event(E.NO_REPLY_NEEDED)
            self._not_needed(run.chat, run.version)
            return True
        if fields := self._fields(run.chat, run.given, answer):
            self._show(run, **fields)
        return bool(fields)

    def _why_dropped(self, run: Run) -> Dropped | None:
        """None if the answer still counts. If the messages changed, that made the chat due again."""
        version = self._chats.version(run.chat) if self._chats.exists(run.chat) else None
        if why := why_dropped(run.version, version, has_newer_card=run.chat in self._by_agent):
            run.log.event(E.RESULT_DROPPED, why=why)
        return why

    def show_from_agent(self, chat: int, run_id: str, answer: Proposal) -> Card | None:
        """The conversation made this for a chat, from the messages as they are now. Returns the card, or None if nothing of
        it can be shown. If no reply is needed, the card of the chat goes."""
        fields = self._fields(chat, self._chats.messages(chat), answer) if answer.shows else {}
        if answer.shows and not fields:
            return None
        self._by_agent.add(chat)
        version = self._chats.version(chat)
        if answer.shows is None:
            self._log.in_run(chat, run_id).event(E.NO_REPLY_NEEDED)
            self._not_needed(chat, version)
            return None
        # The owner asked for it, so it makes a sound. It can have words of any chat, and a later run would only look at what
        # is forgotten in this one. So `as_of` stays 0. What became of it gets on its trace all the same, by `run`.
        return self._put(chat, Became.ASKED, version=version, run=run_id, sound=True, **fields)

    def _not_needed(self, chat: int, version: str) -> None:
        self._chats.change(chat, **self._judged(version))
        card = self._chats.state(chat).card
        if card and card.shows is not Shows.NOT_SURE:  # That one is about what the owner must check.
            self._cards.clear(chat, Became.NOT_NEEDED)

    def _fields(self, chat: int, given: Sequence[Message], answer: Proposal) -> dict[str, Any]:
        """The fields of a card for this answer. Empty if nothing of it can be shown."""
        if answer.shows is not Shows.DRAFT:
            return {"shows": answer.shows, "for_owner": answer.for_owner, "urgent": answer.urgent}
        draft = self._draft(chat, given, answer)
        has_parts = draft["bubbles"] or draft["sticker"]
        if not has_parts and not draft["reaction"]:
            return {}
        is_missing = answer.sticker and not draft["sticker"] and draft["bubbles"] != [answer.sticker]
        shows = Shows.DRAFT if has_parts else Shows.REACTION
        note = NO_STICKER if is_missing else ""
        return {"shows": shows, "urgent": answer.urgent, "serious": answer.serious, "note": note, **draft}

    def _draft(self, chat: int, given: Sequence[Message], answer: Proposal) -> dict[str, Any]:
        """The fields of a card for a draft. What Claude made up, such as a number, isn't in them. All of them are empty if
        the answer is only the id of a sticker that isn't there: nobody sends that as a text."""
        sticker = self._stickers.find(chat, answer.sticker)
        parts = [(each.text, each.reply_to) for each in answer.bubbles]
        # Only a sticker, and there is none for that emoji: then the emoji itself is the reply.
        if sticker or not parts and answer.sticker and is_emoji(answer.sticker):
            parts.append((answer.sticker, answer.sticker_reply_to))
        known = {each.id for each in given}  # Also the owner's own ones. They can reply to these too.
        reaction = as_reaction(answer.reaction)
        if answer.react_to not in {each.id for each in given if each.by is By.PERSON}:
            reaction = ""
        return {
            "bubbles": [text for text, _ in (parts[:-1] if sticker else parts)],
            "sticker": sticker,
            "reply_to": [number if number in known else 0 for _, number in parts],
            "reaction": reaction,
            "react_to": answer.react_to if reaction else 0,
        }

    def failures(self, run: Run) -> int | None:
        return None if self._why_dropped(run) else self._chats.state(run.chat).failures

    def again(self, run: Run, failures: int, at: int) -> None:
        self._chats.change(run.chat, failures=failures, due_at=at)

    def give_up(self, run: Run, why: Why, failures: int) -> None:
        text = DECLINED if why is Why.DECLINED else GAVE_UP.format(count=failures)
        self._show(run, Shows.NO_DRAFT, for_owner=text)

    def _show(
        self, run: Run, shows: Shows, for_owner: str = "", urgent: bool = False, note: str = "", **draft: Any
    ) -> None:
        self._put(
            run.chat,
            Became.REPLACED,
            shows=shows,
            version=run.version,
            run=run.log.run_id,
            for_owner=for_owner,
            **draft,
            note="\n".join(filter(None, [not_seen(run.attachments, self._chats.with_files(run.given)), note])),
            sound=self._rings(run.chat, self._chats.state(run.chat).card, urgent),
            urgent=urgent,
            as_of=run.as_of,
        )

    def _put(self, chat: int, became: Became, version: str, **fields: Any) -> Card:
        """The new card of this chat. `became`: what that means for the one there."""
        old = self._chats.state(chat).card
        before = old if old and old.version == version else None  # As after "shorter".
        since = before.since if before else last_of_owner(self._chats.messages(chat))
        card = Card(**fields, version=version, since=since)
        self._chats.change(chat, **self._judged(version), card=self._cards.after(old, card))
        self._outcomes.tell(chat, old, became)
        return card

    def _rings(self, chat: int, before: Card | None, urgent: bool) -> bool:
        """If a card that the owner didn't ask for makes a sound: once by day, and once when the chat gets urgent. Of
        the cards that come from a start, the first one rings for all."""
        if urgent:  # After an unclear send, once more: a missed emergency is worse than one extra ring.
            return before is None or not before.urgent or before.shows is Shows.NOT_SURE
        if before is not None or is_night(self._clock()):
            return False
        if chat not in self._from_start:
            return True
        self._from_start.discard(chat)
        first, self._start_rang = not self._start_rang, True
        return first

    @staticmethod
    def _judged(version: str) -> dict[str, Any]:
        """The fields of the state once Claude has looked at the chat as it is now."""
        return {"due_at": None, "judged": version, "failures": 0}
