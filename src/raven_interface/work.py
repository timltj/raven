"""What the bot asks of the agent.

    POST   /work               a `Work`; the answer is a stream of `events.py` that ends with `End`
    POST   /work/<id>/stop     end this one now; its `End` still comes, in its stream
    DELETE /work/<id>          the bot has stored its `End`, so the agent forgets it
    POST   /work/<id>/answer   an `Answer` to an event that Claude waits for; 410 if nobody waits for it any more
    GET    /settings           gives `Choices`: the settings, and what can be chosen
    PUT    /settings           `Settings`; gives `Choices` too, or 400 if one of them can't be chosen
    PUT    /memory             `Known`: what the bot knew before there was an agent. The status says
                               if the agent took it: see `Took`. A memory that is there already stays as it is
    GET    /memory             the `Memory` as it is now, or 404 if there is none yet

    Attachments have paths of their own: `attachments.py`.

**The bot stores each `Work` with its id before it sends it, and sends the same one again until it has the `End`.** For an
id that the agent knows, it starts nothing: the stream begins from its first event again. So a stop of either one loses
nothing, and does nothing twice.
"""

from enum import IntEnum
from typing import Annotated, Literal
from uuid import uuid4

from pydantic import BaseModel, ConfigDict, Field, TypeAdapter

HOST, PORT = "agent", 8000  # In the network that only the agent and the bot have.


class Sent(BaseModel):
    """Something that goes over the interface. The agent stores some of them, so a new field needs a default."""

    model_config = ConfigDict(frozen=True, extra="ignore")


# Not a count: after a damaged file it would start again, and the agent would give an old answer to new words. It is a part
# of a path and of the name of a file, so it has a fixed form.
WorkId = Annotated[str, Field(pattern=r"^[0-9a-f]{32}$")]


def new_id() -> str:
    return uuid4().hex


class OnCard(Sent):
    """The owner replied to a card."""

    chat: int
    shows: str  # A word of the app, such as "draft".
    card: list[dict[str, str | int]] | str  # The parts of the draft, or what else it says to the owner.
    to_change: bool = False  # It answers "What should I change?".


class Words(Sent):
    """The owner typed something. It goes into the conversation, also while an answer is being written."""

    kind: Literal["words"] = "words"
    id: WorkId
    at: int  # When they typed it, in seconds since 1970.
    text: str  # Exactly as they typed it, but without private details.
    files: list[int] = []  # The messages of the owner to the bot that brought an attachment with these words.
    card: OnCard | None = None
    replied_to: str = ""  # The text of another message of their chat with Raven, if they replied to one.
    # What the conversation must know before these words, one sentence of the app each, such as what became of a card or
    # which messages no longer count. Never a word of a person.
    news: list[str] = []


class NewConversation(Sent):
    """`/clear`: end what is being answered, and delete the conversation with its file."""

    kind: Literal["new_conversation"] = "new_conversation"
    id: WorkId


class CardFor(Sent):
    """A person wrote, so a side session prepares a card for their chat. The messages are in the history already, and it reads
    no other chat."""

    kind: Literal["card_for"] = "card_for"
    id: WorkId
    chat: int
    name: str  # The first name of the person, as they call themselves.
    files: list[int] = []  # The messages with an attachment that it looks at. The agent has them already.
    maybe_sent: list[str] = []  # Messages of drafts, and nobody knows if they arrived.
    emojis: dict[str, list[str]] = {}  # Of the stickers that a card can have.
    stickers: str = ""  # A line for each sticker, with its id and what is on it. Empty if nobody has looked at them.


class Correct(Sent):
    """Messages of this chat were edited or deleted. The history has that already. What the memory has from them goes, also in
    the files of others. `End.corrected` says from where. If the end has a `why`, some of it can still be there."""

    kind: Literal["correct"] = "correct"
    id: WorkId
    chat: int
    edited: list[int] = []
    deleted: list[int] = []
    is_gone: bool = False  # The whole chat was deleted, so the file of the person goes, and their line in the index.
    by_program: bool = False  # Claude failed too often. Each entry that names one of the messages goes as a whole.


class Learn(Sent):
    """Once a day: a side session brings the memory of one person up to date, from the messages after `since` up to
    `until`. `End.changed` says if it did. If the end has a `why`, nothing was learned from them."""

    kind: Literal["learn"] = "learn"
    id: WorkId
    chat: int
    name: str  # The first name, for the file of a new person.
    since: int
    until: int


class LookAtStickers(Sent):
    """A side session says what is on these. The bot gave their pictures before, as attachments of `STICKERS` in
    `attachments.py`, and takes them away after the end. `End.shows` has the answer."""

    kind: Literal["look_at_stickers"] = "look_at_stickers"
    id: WorkId
    emojis: dict[int, str]  # By the number of the sticker.


# A new kind of work is one more class here.
Work = Annotated[Words | NewConversation | CardFor | Correct | Learn | LookAtStickers, Field(discriminator="kind")]
WORK: TypeAdapter[Work] = TypeAdapter(Work)


class Answer(Sent):
    """What the bot says to an event that Claude waits for. The bot stores it first, and gives it again each time that it
    hears the same event again. It can come twice."""

    event: str  # Its id.
    said: str = ""  # To a `Card`: one or more sentences of the app for Claude.
    # To a `Question`, by the text of each question, as the SDK takes them: labels with ", " between them, or what the owner
    # typed.
    answers: dict[str, str] = {}


Effort = Literal["low", "medium", "high"]


class Settings(Sent):
    """What the owner chooses in `/settings`. The agent stores them. No token is here, and nothing about Send or another
    safety rule."""

    model: str = "claude-opus-5-6"  # For all that Claude does here: the conversation and the side sessions.
    effort: Effort = "low"
    tools_off: list[str] = []  # The ids of `ToolChoice`.
    skills_off: list[str] = []  # The ids of `SkillChoice`.
    shows_thinking: bool = True  # If not, no `Thinking` comes.


class ModelChoice(Sent):
    id: str
    name: str
    about: str = ""
    efforts: list[Effort] = []  # Empty if it has none to choose.


class ToolChoice(Sent):
    """Tools of the SDK that belong together, in words for the owner."""

    id: str
    name: str


class SkillChoice(Sent):
    id: str  # Its name: small letters, digits and "-", at most 40.
    about: str = ""  # If it isn't ours, Claude wrote it, perhaps with words of a stranger.
    is_ours: bool = False  # It comes with Raven. Claude wrote the others for the owner.


class Choices(Sent):
    """All that the page needs. Only the agent knows which models, tools and skills there are."""

    settings: Settings
    models: list[ModelChoice]
    tools: list[ToolChoice]
    skills: list[SkillChoice] = []


class Person(Sent):
    chat: int
    name: str  # Their first name.
    files: dict[str, str]  # The texts by the names of the files, as the bot has them.


class Known(Sent):
    """What the bot knew before there was an agent. It sends it at each start, and the agent takes it once."""

    voice: str
    facts: str
    people: list[Person]


class Took(IntEnum):
    """The status of the answer to `Known`."""

    NOW = 201
    BEFORE = 200  # The very same, in an earlier call.
    NO = 204  # It has a memory that didn't come from this.


VOICE, FACTS, INDEX = "voice.md", "facts.md", "MEMORY.md"


class MemoryFile(Sent):
    name: str
    text: str
    chat: int | None = None  # None if it isn't the file of a person.


class Memory(Sent):
    files: list[MemoryFile]
