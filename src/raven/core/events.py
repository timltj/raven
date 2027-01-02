"""The catalogue of everything that the log can say.

A code never changes its meaning, and is never used again after its event is gone. Each area has its own block below, in
the order of the areas. A new event goes at the end of its block, with the next number.
"""

from dataclasses import dataclass
from enum import IntEnum, StrEnum


class Severity(IntEnum):
    DEBUG = 10
    INFO = 20
    WARNING = 30
    ERROR = 40
    CRITICAL = 50


@dataclass(frozen=True)
class Event:
    code: str
    name: str
    severity: Severity
    meaning: str  # And what to do, if the owner has to do something.


DEBUG, INFO, WARNING, ERROR, CRITICAL = Severity

# --- the words that a field can have ---------------------------------------------------


class Word(StrEnum):
    """A short word of the app. The log takes no other text. For a new field, make a class of its words here."""


class Kind(Word):
    """What a run of Claude is for."""

    CONVERSATION = "conversation"  # What the owner typed, about all chats.
    REPLY = "reply"  # A card, because a person wrote.
    SAVE = "save"  # Once a day: what the new messages of a chat taught goes into the memory.
    STICKERS = "stickers"  # Looks at the stickers of a pack that the owner gave the bot. It knows no chat.


class Why(Word):
    """Why a run gave no answer."""

    UNUSABLE = "unusable"  # The answer doesn't fit, or there is none.
    DECLINED = "declined"
    PLAN_LIMIT = "plan_limit"  # Also the one of an API key, or no credit left.
    SERVICE_DOWN = "service_down"
    TOKEN_REFUSED = "token_refused"
    MODEL_REFUSED = "model_refused"  # The plan doesn't have it any more.


class Skipped(Word):
    """Why a message is not stored."""

    GROUP = "group"
    BOT = "bot"
    SERVICE = "service"  # Telegram's own account, which sends login codes.
    SAVED_MESSAGES = "saved_messages"


class Dropped(Word):
    """Why a result is not used."""

    CHAT_CHANGED = "chat_changed"
    CHAT_GONE = "chat_gone"
    NEWER_CARD = "newer_card"  # The conversation dealt with the chat during the run.


class Shows(Word):
    """What a card shows."""

    DRAFT = "draft"
    QUESTION = "question"
    NO_DRAFT = "no_draft"
    NOT_SURE = "not_sure"  # Nobody knows if a message arrived.
    REACTION = "reaction"  # Only that the owner could add one.


class Button(Word):
    """The first part of the data of each button. `app.py` says who answers it."""

    CHANGE = "change"
    PEOPLE = "people"  # Another page of the people with a memory.
    SEND = "send"
    COPY = "copy"
    MEMORY = "memory"  # Show the memory of a chat.
    INBOX = "inbox"  # Another page of the inbox.
    CARD = "card"  # Bring the card of a chat that waits.
    PACKS = "packs"  # Another page of the sticker packs.
    PACK = "pack"  # Show one of them.
    REMOVE = "remove"  # Ask if it must go.
    REMOVE_YES = "remove_yes"  # It goes. This one is red.
    HELP = "help"
    STATUS = "status"
    DETAILS = "details"  # A page of what is behind the status.
    ANSWER = "answer"  # To a question of Claude in the conversation.
    SETTINGS = "settings"  # A page of the settings.
    CHOOSE = "choose"  # Change one of them.
    HERE = "here"  # The number of the page that is open. It does nothing.
    DISMISS = "dismiss"  # The card goes, and nothing is sent.


class By(Word):
    PERSON = "person"
    OWNER = "owner"


class FileKind(Word):
    """What Telegram calls it. What it really is, only its first bytes say."""

    PHOTO = "photo"
    FILE = "file"
    STICKER = "sticker"
    VIDEO_STICKER = "video_sticker"
    ANIMATED_STICKER = "animated_sticker"  # A drawing in motion. Only Telegram's apps can show it.
    VIDEO = "video"
    VIDEO_MESSAGE = "video_message"
    GIF = "gif"  # Telegram makes a video without sound of it.
    SONG = "song"
    VOICE_MESSAGE = "voice_message"

    @property
    def in_words(self) -> str:
        return "GIF" if self is FileKind.GIF else self.value.replace("_", " ")


class FileIs(Word):
    """What the content of a file says, and how Claude sees it."""

    IMAGE = "image"
    PDF = "pdf"
    TEXT = "text"
    VIDEO = "video"  # Claude sees several pictures.
    ZIP = "zip"
    WORD = "word"
    EXCEL = "excel"
    POWERPOINT = "powerpoint"


class NotOpened(Word):
    """Why nobody can look at a file."""

    TOO_LARGE = "too_large"
    GONE = "gone"  # Telegram, or the chat, doesn't have it any more.
    NOT_EXPORTED = "not_exported"  # It is from before the bot was connected, and only its description came in.
    OTHER_KIND = "other_kind"
    NO_ANSWER = "no_answer"  # From Telegram.
    DAMAGED = "damaged"  # Or it is made so that opening it never ends.
    EMPTY = "empty"
    LOCKED = "locked"  # It has a password.
    ONLY_SOUND = "only_sound"
    NO_TIME = "no_time"  # The ones before it took it all.
    ZIP = "zip"  # In another zip.
    NOT_TRIED = "not_tried"  # In a zip with more than there was time or room for.
    TOO_MANY = "too_many"  # More wait in a chat than one run gets, and this is an older one.
    FAILED = "failed"  # An error of the app or of the disk, or the agent stopped each time that it opened this one.


class NoSend(Word):
    """Why a tap on Send sends nothing. The last three are also the reasons why a card has no Send."""

    OLD_CARD = "old_card"
    CHAT_CHANGED = "chat_changed"
    NOT_CONNECTED = "not_connected"
    NO_RIGHT = "no_right"
    TOO_LATE = "too_late"


class Unsure(Word):
    """Why nobody knows if a message arrived."""

    NO_ANSWER = "no_answer"  # No clear answer from Telegram.
    STOPPED = "stopped"  # The app, or the send, stopped in between.


# --- APP: the program itself -----------------------------------------------------------

APP_STARTED = Event("APP-001", "app_started", INFO, "The bot runs.")
APP_STOPPED = Event("APP-002", "app_stopped", INFO, "Someone stopped the bot.")
APP_CRASHED = Event("APP-003", "app_crashed", CRITICAL, "A bug stopped the bot. Docker starts it again.")
WORK_FAILED = Event("APP-004", "work_failed", ERROR, "A bug ended one piece of work. The bot goes on without it.")

# --- AUTH: whom the app obeys ----------------------------------------------------------

ACCOUNT_PAIRED = Event("AUTH-001", "account_paired", INFO, "The bot obeys this account from now on, and no other.")
PAIRING_WAITS = Event("AUTH-002", "pairing_waits", INFO, "Nobody has paired yet. Send the code to the bot.")
WRONG_CODE = Event("AUTH-003", "wrong_code", WARNING, "Someone wrote to the bot without the right code.")
STRANGER_IGNORED = Event("AUTH-004", "stranger_ignored", WARNING, "Another account wrote to the bot or tapped.")

# --- CONN: the connection to the owner's account ---------------------------------------

CONNECTED = Event("CONN-001", "connected", INFO, "The owner's chats come in. The fields are the rights that they gave.")
DISCONNECTED = Event(
    "CONN-002", "disconnected", WARNING, "No chat comes in. Connect the bot again in Telegram's settings."
)
FOREIGN_CONNECTION = Event(
    "CONN-003", "foreign_connection", WARNING, "Another account connected the bot. Nothing of it is stored."
)

# --- TG: Telegram ----------------------------------------------------------------------

TELEGRAM_FAILS = Event("TG-001", "telegram_fails", WARNING, "Telegram gives no answer. The bot tries again by itself.")
TELEGRAM_WORKS = Event(
    "TG-002",
    "telegram_works",
    INFO,
    "Telegram answers again. The field says how many seconds of it the host slept, such as with its lid closed.",
)
WRITE_REFUSED = Event(
    "TG-003", "write_refused", ERROR, "The gateway stopped a call that could write to a person. This is a bug."
)
UPDATE_UNREADABLE = Event(
    "TG-004", "update_unreadable", ERROR, "The bot can't read an update and skips it. Look at the real chat."
)
BOT_TOKEN_REFUSED = Event(
    "TG-005", "bot_token_refused", CRITICAL, "Telegram doesn't accept the token of the bot. Put a new one in .env."
)
MESSAGE_REFUSED = Event(
    "TG-006", "message_refused", ERROR, "Telegram will never accept a message for the owner, such as the digest."
)
FILE_OPENED = Event("TG-007", "file_opened", INFO, "Claude got a photo or a file from Telegram. Size is in kilobytes.")
FILE_NOT_OPENED = Event("TG-008", "file_not_opened", WARNING, "Claude can't look at a file. The field says why.")
MENU_NOT_SET = Event("TG-009", "menu_not_set", WARNING, "Telegram didn't take the list of commands. Typing them works.")
DESCRIPTION_NOT_SET = Event(
    "TG-010",
    "description_not_set",
    WARNING,
    "Telegram didn't take the text for an empty chat with the bot. Everything else works.",
)

# --- MSG: messages in the chats --------------------------------------------------------

MESSAGE_STORED = Event("MSG-001", "message_stored", DEBUG, "A new message is in the folder of its chat.")
MESSAGE_EDITED = Event("MSG-002", "message_edited", DEBUG, "The stored message has the new words.")
MESSAGES_DELETED = Event("MSG-003", "messages_deleted", DEBUG, "Deleted messages are gone here too.")
MESSAGE_SKIPPED = Event("MSG-004", "message_skipped", DEBUG, "A message that the bot never stores.")
MESSAGE_REPEATED = Event("MSG-005", "message_repeated", DEBUG, "Telegram gave a message twice. Nothing changed.")

# --- CHAT: a chat and its folder -------------------------------------------------------

CHAT_STARTED = Event("CHAT-001", "chat_started", INFO, "The first message of a chat: it has a folder now.")
CHAT_DELETED = Event("CHAT-002", "chat_deleted", INFO, "The folder of the chat is gone, with all that was in it.")
# CHAT-003 to 005 were for what the owner typed about one chat. No other event may have these codes.

# --- JOB: what is due ------------------------------------------------------------------

REPLY_DUE = Event("JOB-001", "reply_due", DEBUG, "Claude looks at the chat in so many seconds, if nothing comes.")
RUN_WAITS = Event("JOB-002", "run_waits", WARNING, "The run failed. It comes again in so many seconds.")

# --- RUN: one run of Claude ------------------------------------------------------------

RUN_STARTED = Event("RUN-001", "run_started", INFO, "Claude works on this chat.")
RUN_FINISHED = Event("RUN-002", "run_finished", INFO, "Claude answered. Cost is in dollars (list price).")
RUN_FAILED = Event("RUN-003", "run_failed", ERROR, "Claude gave no answer that can be used. The field says why.")
RESULT_DROPPED = Event("RUN-004", "result_dropped", INFO, "The chat changed during the run, so its answer is old.")
CLAUDE_UNAVAILABLE = Event(
    "RUN-005",
    "claude_unavailable",
    WARNING,
    "The limit, an outage, the token or key, or the model. The message in the bot chat says what to do.",
)
NO_REPLY_NEEDED = Event("RUN-006", "no_reply_needed", INFO, "Claude says that the chat needs no reply.")

# LOCK-001 to 003 were for the sandbox around a run, and SESS-001 to 003 for the session of each chat. No other event may
# have these codes.

# --- MEM: the memory of Claude ---------------------------------------------------------

# MEM-001 to 004, 006 and 007 were for the memory that each chat had. No other event may have these codes.
MEMORY_CORRECTED = Event(
    "MEM-005", "memory_corrected", INFO, "A message was edited or deleted, and so many files of the memory changed."
)

# --- CARD: the cards in the owner's bot chat -------------------------------------------

CARD_SHOWN = Event("CARD-001", "card_shown", INFO, "The owner has a new card for this chat.")
CARD_REMOVED = Event("CARD-002", "card_removed", INFO, "The card is gone, because nothing waits any more.")
CARD_REFUSED = Event(
    "CARD-003", "card_refused", ERROR, "Telegram will never accept this card, so the owner doesn't see it."
)
BUTTON_TAPPED = Event("CARD-004", "button_tapped", DEBUG, "The owner tapped a button.")

# --- SEND: what goes to a person -------------------------------------------------------

PART_SENT = Event("SEND-001", "part_sent", INFO, "Telegram took this message of the draft that the owner tapped.")
DRAFT_SENT = Event("SEND-002", "draft_sent", INFO, "All messages of the draft are out.")
SEND_REFUSED = Event("SEND-003", "send_refused", INFO, "The bot sent nothing after a tap. The field says why.")
SEND_REJECTED = Event(
    "SEND-004", "send_rejected", WARNING, "Telegram didn't take this message of the draft, or was not reached."
)
SEND_UNCLEAR = Event(
    "SEND-005",
    "send_unclear",
    ERROR,
    "This message may have arrived or not. Look at the chat. It never goes out again.",
)
CHAT_READ = Event("SEND-006", "chat_read", DEBUG, "The chat is marked as read after a send.")
READ_FAILED = Event("SEND-007", "read_failed", WARNING, "The draft is out, but the chat is not marked as read.")
SEND_CHANGED = Event("SEND-008", "send_changed", DEBUG, "The card has a Send button now, or has lost it.")
STICKER_REFUSED = Event(
    "SEND-009", "sticker_refused", WARNING, "The owner can't see this sticker, so the draft is without it."
)
PACK_ADDED = Event("SEND-010", "pack_added", INFO, "The owner gave the bot a pack with so many stickers.")
PACK_REFUSED = Event(
    "SEND-011", "pack_refused", WARNING, "Telegram didn't give a pack, or no sticker in it can be used."
)
STICKERS_SEEN = Event(
    "SEND-012", "stickers_seen", INFO, "Claude looked at so many stickers of the owner's packs, and described so many."
)
PACK_REMOVED = Event("SEND-013", "pack_removed", INFO, "The owner removed a pack with so many stickers.")

# ASSIST-001 to 020 were for the Assistant, for its files and links, and for code that ran after a tap. No other event may
# have these codes.

# --- AGENT: the container that has the one conversation --------------------------------

AGENT_ASKED = Event(
    "AGENT-001", "agent_asked", INFO, "What the owner typed waits for the agent. The field says if it was /clear."
)
AGENT_ANSWERED = Event("AGENT-002", "agent_answered", INFO, "The agent answered. Cost is in dollars (list price).")
AGENT_AWAY = Event(
    "AGENT-003",
    "agent_away",
    WARNING,
    "The agent gives no answer, and the owner knows. It comes back by itself, or `docker logs raven-agent` says why not.",
)
AGENT_BACK = Event("AGENT-004", "agent_back", INFO, "The agent answers again.")
AGENT_GOT_MEMORY = Event(
    "AGENT-005", "agent_got_memory", INFO, "The agent had no memory yet, and has now all that the bot knew until today."
)
AGENT_QUESTION = Event(
    "AGENT-006", "agent_question", INFO, "Claude asks the owner something, and waits for the answer."
)
AGENT_LEARNED = Event(
    "AGENT-007",
    "agent_learned",
    INFO,
    "Claude read the new messages of a chat for its memory, once a day. The field says if the memory changed.",
)
AGENT_KEPT_MEMORY = Event(
    "AGENT-008",
    "agent_kept_memory",
    WARNING,
    "The bot has a memory from before, and the agent has another one, which stays. The older files stay too, unused.",
)

# --- FILE: files on the disk -----------------------------------------------------------

WRITE_FAILED = Event(
    "FILE-001", "write_failed", ERROR, "The bot can't write to the disk. Is it full? Nothing is lost, it tries again."
)
FILE_DAMAGED = Event("FILE-002", "file_damaged", ERROR, "A file can't be read. It is set aside, and a new one starts.")
VOICE_COPIED = Event("FILE-003", "voice_copied", INFO, "The voice and the facts are copied from me/, once.")

# --- TRACE: what the owner can look at in MLflow ----------------------------------------

TRACES_DELETED = Event(
    "TRACE-001", "traces_deleted", INFO, "Every trace that could have something deleted or forgotten is gone too."
)
MLFLOW_FAILS = Event(
    "TRACE-002",
    "mlflow_fails",
    WARNING,
    "MLflow gives no answer, so new traces get lost. What must go from the old ones goes as soon as it works again.",
)
MLFLOW_WORKS = Event("TRACE-003", "mlflow_works", INFO, "MLflow answers again.")

# --- ALERT: what the owner must hear ---------------------------------------------------

LINK_BROKEN = Event(
    "ALERT-001", "link_broken", WARNING, "Claude wrote a link that is in no message. It can't be opened now."
)
TROUBLE_TOLD = Event(
    "ALERT-002", "trouble_told", INFO, "The owner has the one message that Claude can't work now, and why."
)
TROUBLE_OVER = Event("ALERT-003", "trouble_over", INFO, "Claude works again, so that message is gone.")
DIGEST_TOLD = Event(
    "ALERT-004",
    "digest_told",
    INFO,
    "The digest of the day, or one that was missed. If it is empty, the owner gets none.",
)
# ALERT-005 was for a question of the app without an answer. No other event may have this code.


def catalogue() -> list[Event]:
    return [each for each in globals().values() if isinstance(each, Event)]
