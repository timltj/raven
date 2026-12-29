"""What Claude proposes for a chat, and if a card can show it. It comes from the agent, so nothing here trusts it."""

from typing import Literal

from pydantic import BaseModel, model_validator

from raven.core.events import Shows
from raven.telegram.rich_text import units

# As Telegram counts. A message has room for 4096, and a card has more to say than the draft. See `card_text.py`.
MAX_ON_CARD = 2900
REPLY_ROOM = 40  # For the line above a bubble with the shortest words of the message that it replies to.


class Bubble(BaseModel):
    text: str
    reply_to: int  # The number of a message, or 0.


class Proposal(BaseModel):
    kind: Literal["draft", "question", "no_reply"]
    bubbles: list[Bubble] = []
    sticker: str = ""  # The id of one, or an emoji. The app takes the sticker for it.
    sticker_reply_to: int = 0
    reaction: str = ""  # An emoji. The card suggests it, and the owner adds it.
    react_to: int = 0
    question: str = ""
    serious: bool = False  # The card tells the owner to review this draft.
    urgent: bool = False

    @model_validator(mode="after")
    def _can_be_shown(self) -> Proposal:
        self.bubbles = [
            Bubble(text=each.text.strip(), reply_to=each.reply_to) for each in self.bubbles if each.text.strip()
        ]
        self.sticker = self.sticker.strip()
        self.reaction = self.reaction.strip()
        needs_no_text = self.shows is Shows.DRAFT and not self.bubbles and (self.sticker or self.reaction)
        if self.shows and not needs_no_text and not 0 < self._size <= MAX_ON_CARD:
            raise ValueError("no text, or too much")
        return self

    @property
    def _size(self) -> int:
        """Of all that the owner sees of it."""
        if self.shows is not Shows.DRAFT:
            return units(self.for_owner)
        replies = [each for each in self.bubbles if each.reply_to]
        return units("\n\n".join(each.text for each in self.bubbles)) + REPLY_ROOM * len(replies)

    @property
    def shows(self) -> Shows | None:
        """What the card shows. None if the chat needs no reply."""
        return {"draft": Shows.DRAFT, "question": Shows.QUESTION}.get(self.kind)

    @property
    def for_owner(self) -> str:
        """What the card says to the owner in place of a draft."""
        return self.question.strip()
