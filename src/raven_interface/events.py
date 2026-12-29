"""What the agent gives back for one `Work`: a stream with one JSON object on each line. The last one is `End`.

Two kinds of events are in it:
- `Thinking`, `Text`, `Taken` and `Alive` are only for the moment. If the bot misses some, nothing is lost: `End` has the
  whole text.
- `Question`, `QuestionOver`, `Card`, `ShowStickers`, `FileWanted`, `FileNotSeen` and `End` count. The agent stores each one before it sends
  it. In a stream that begins again they come again. So those that Claude waits for have an id, and the bot stores which ones
  it has dealt with.
"""

from enum import StrEnum
from typing import Annotated, Any, Literal

from pydantic import Field, TypeAdapter, field_validator

from raven_interface.trace import Trace
from raven_interface.work import Sent


class Taken(Sent):
    """The first one: the work is on the agent's disk. The bot sends the next words only after it, so they keep their
    order."""

    kind: Literal["taken"] = "taken"


class Alive(Sent):
    """Nothing is new. It comes after so many quiet seconds, so that the bot can tell a long thought from a lost
    connection."""

    kind: Literal["alive"] = "alive"


ALIVE_EVERY = 10  # Seconds.


class Thinking(Sent):
    """The next piece of a thought."""

    kind: Literal["thinking"] = "thinking"
    text: str


class Text(Sent):
    """The next piece of the answer. All pieces together are the text of `End`."""

    kind: Literal["text"] = "text"
    text: str


class Choice(Sent):
    label: str
    description: str = ""


class Asked(Sent):
    text: str
    choices: list[Choice]
    several: bool = False  # More than one can be chosen.


class Question(Sent):
    """Claude waits for an `Answer`, for as long as it takes."""

    kind: Literal["question"] = "question"
    id: str
    questions: list[Asked]


class QuestionOver(Sent):
    """The agent or its engine stopped, so nobody waits for this answer any more. Claude can ask again, with a new id. After
    an `End`, the questions of that work are over too, and this doesn't come."""

    kind: Literal["question_over"] = "question_over"
    id: str


class Part(Sent):
    """One message of a draft."""

    text: str
    reply_to: int = Field(default=0, description="The number of the message that it answers as a direct reply, or 0.")


class CardContent(Sent):
    """What Claude fills in for a card in a side session, which has only one chat. The descriptions are for Claude."""

    shows: Literal["draft", "question", "no_reply"]
    parts: list[Part] = Field(default=[], description="Of a draft: each one is a message to the person.")
    sticker: str = Field(
        "", description="Of a draft: its last message is this sticker. An emoji, or an id that you got."
    )
    sticker_reply_to: int = 0
    reaction: str = Field(
        default="", description="Of a draft: an emoji that the owner could put on a message themselves."
    )
    react_to: int = Field(default=0, description="The number of that message of the person.")
    serious: bool = Field(
        default=False,
        description="Of a draft: the person is hurt, upset or has bad news, or asks where they stand with the owner. The "
        "card then tells the owner to review it.",
    )
    for_owner: str = Field(default="", description="The question to the owner.")
    urgent: bool = False

    @field_validator("shows", mode="before")
    @classmethod
    def _key_points(cls, given: Any) -> Any:
        """In work that the agent stored before the update, a serious message can still have these."""
        return "question" if given == "key_points" else given


class CardFields(CardContent):
    """The same in the conversation, which knows all chats."""

    chat: int = Field(description="The number of the chat, from index.json.")
    version: str = Field(description="The version in the last line of the file of this chat, as you read it.")


class Card(CardFields):
    """What Claude proposes for a chat. The bot checks it, shows it, and alone can send it, after a tap. Claude waits for an
    `Answer` with what became of it."""

    kind: Literal["card"] = "card"
    id: str


class ShowStickers(Sent):
    """Claude wants the owner to see these stickers, so that they can choose one. They are only for the owner's chat with the
    bot. Claude waits for an `Answer`."""

    kind: Literal["show_stickers"] = "show_stickers"
    id: str
    stickers: list[str]  # Their ids, in the order in which the owner sees them.


class FileWanted(Sent):
    """Claude needs an attachment that isn't there, and only the bot can download it. The bot gives it with a `PUT`, as all
    others (`attachments.py`), and then says with an `Answer` that it is there."""

    kind: Literal["file_wanted"] = "file_wanted"
    id: str
    chat: int
    message: int


class FileNotSeen(Sent):
    """Claude asked for this attachment, and can see nothing of it. The bot tells the owner with the answer."""

    kind: Literal["file_not_seen"] = "file_not_seen"
    chat: int
    message: int
    why: str


class Reason(StrEnum):
    """Why an answer isn't whole. The log can have these words, so no text of anyone is ever one."""

    STOPPED = "stopped"  # The owner stopped it, or started a new conversation.
    DECLINED = "declined"
    FAILED = "failed"
    # With these, no other answer can come now either.
    PLAN_LIMIT = "plan_limit"
    SERVICE_DOWN = "service_down"
    TOKEN_REFUSED = "token_refused"
    MODEL_REFUSED = "model_refused"
    # The proxy lets nothing of this conversation through any more. Only a new one helps.
    PROXY_REFUSED = "proxy_refused"


class End(Sent):
    """The work is over. The bot stores this, then shows it, and then lets the agent forget the work."""

    kind: Literal["end"] = "end"
    text: str = ""  # Of the whole answer, also of one that was stopped.
    why: Reason | None = None  # None if all went well.
    # The owner typed this during another answer, and that one has the answer to both. Then the text here is empty.
    answered_with: str = ""
    # Whose files of the memory had something from a message that was deleted or edited. None in it is a file of nobody, such
    # as the facts, or that nobody knows whose. Whatever read one of these files can know the old words. `Correct` always says
    # it, except if the agent stopped.
    corrected: list[int | None] | None = None
    links: list[
        str
    ] = []  # That a search or a page of the web gave in this answer. The bot breaks those of Claude alone.
    changed: bool = False  # Of `Learn`: the memory of the person is another one now.
    shows: dict[int, str] = {}  # Of `LookAtStickers`: what is on each one that Claude could make out.
    cost: float = 0.0  # Of this answer alone, in dollars at list price.
    steps: int = 0
    seconds: float = 0.0
    trace: Trace | None = None  # None if nothing began, or if another end has it.


Event = Annotated[
    Taken | Alive | Thinking | Text | Question | QuestionOver | Card | ShowStickers | FileWanted | FileNotSeen | End,
    Field(discriminator="kind"),
]
EVENT: TypeAdapter[Event] = TypeAdapter(Event)
