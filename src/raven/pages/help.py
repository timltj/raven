"""`/help`: a front page and a page for each topic, all in one message. An unknown command shows it too.

What the settings turn off is shown as off, and its examples go. Each sentence has to be true, so correct it here when
the app changes.
"""

from collections.abc import Callable
from dataclasses import dataclass

from raven.core.clock import Night
from raven.core.events import Button
from raven.telegram.bot_chat import MENU, BotChat, Buttons
from raven.telegram.pagination import TO_HELP
from raven.telegram.rich_text import RichText, bold, lines, paragraphs, title

HELP = Button.HELP.value
WAITING = ("Who's waiting", f"{Button.INBOX}:0")
FRONT = paragraphs(
    lines(title("Hi, I'm Raven"), "I read your chats and write replies for you. You decide what gets sent."),
    lines(
        "You can just talk to me:",
        '"tell Ben I\'m late"',
        '"what did Ben say about Friday?"',
        '"Mira\'s cat is called Biscuit"',
    ),
    "Want to know more? Pick a topic.",
)


@dataclass(frozen=True)
class Chosen:
    """The settings that the help speaks of."""

    digest_at: int | None
    night: Night
    messages_kept: int


@dataclass(frozen=True)
class Topic:
    name: str
    text: Callable[[Chosen], RichText]  # Without the title.
    opens: tuple[str, str] | None = None  # The button to the page that it is about.


def _is_off(what: str) -> str:
    return f"{what} is off. You can turn it on in the .env file."


def _drafts(chosen: Chosen) -> RichText:
    return paragraphs(
        "When someone needs a reply, I write one and show it to you, right below what's new from them. If a part of it "
        "answers one message, you see which one. I may also suggest a reaction, but only you can add it.",
        "Tap "
        + bold("Send")
        + " and it goes out exactly as you see it. To change a word yourself, tap "
        + bold("Copy to chat")
        + ". That opens the chat with the text already typed in. If someone has no username, you'll see "
        + bold("Copy text")
        + " instead, and you paste it.",
        lines(
            "Not happy with it? Reply to the draft and tell me:",
            '"shorter"',
            '"say yes, but not before 8"',
            "\"never say 'kind regards' to Alex\"",
        ),
        "Need no reply? Tap Dismiss, and the card goes away.",
        "I'll ask you before I promise a day, a price or anything else. If a message is serious, the "
        "draft says so, and you review it.",
        "Telegram only lets me send within 24 hours of their last message. After that, copy the draft and send it "
        "yourself.",
    )


def _write(chosen: Chosen) -> RichText:
    return paragraphs(
        "Tell me who and what, and I'll write it. You see it before it goes out.",
        lines(
            '"tell Ben I\'m late"',
            '"ask Mira if she still has my book"',
            '"send Ben a sticker that says good luck"',
            '"show me ten stickers with cats"',
        ),
        "If it could be more than one person, I'll ask you which one you mean.",
        "I can only do this in private chats, not in groups.",
    )


def _questions(chosen: Chosen) -> RichText:
    return paragraphs(
        lines(
            "Ask me anything about your chats:",
            '"what did Alex say about the budget?"',
            '"who asked me something this week?"',
        ),
        lines("I can look things up on the web too:", '"when does the trade fair open?"'),
        "While I work on something you typed, you can see what I'm thinking, and you can stop me there. If only you can "
        "decide something, I ask you.",
        "Need some code? I can write it and try it out.",
        "I remember what we talked about, so you can keep asking, also days later. To start fresh, send /clear: it empties "
        f"this chat too. In each chat I can see at most the last {chosen.messages_kept} messages.",
    )


def _files(chosen: Chosen) -> RichText:
    return paragraphs(
        "Ask me about something you were sent, or send it to me yourself.",
        lines('"what\'s the total in the PDF from Sam?"', "\"what's in Mira's photo?\""),
        "I can open photos, stickers, PDFs, Word, Excel, PowerPoint, text and zip files, up to 20 MB each. With videos I "
        "look at a few pictures from them, but I can't hear anything. That goes for voice messages too.",
        "I can only open web pages on the sites that are listed in the .env file on the computer I run on. You can add "
        "more there. Restart me afterwards.",
    )


def _memory(chosen: Chosen) -> RichText:
    return paragraphs(
        "I remember things about the people you write with, so my drafts fit them. You can teach me:",
        lines(
            '"Mira\'s cat is called Biscuit"',
            '"I stopped eating meat"',
            '"that draft was too stiff"',
            '"forget what you know about Ben\'s job"',
        ),
        "Once a day I also learn from what's new in your chats. You can open my memory and read all of it. If something is "
        "wrong there, just tell me.",
        'What I know about one person stays out of a draft for someone else, unless you ask for it. And plans like "free on '
        "Friday\" I use once and don't keep.",
    )


def _stickers(chosen: Chosen) -> RichText:
    return paragraphs(
        "I can put a sticker in a draft when it fits. You always see it before you send it.",
        lines(
            "To add a pack, send me one sticker from it. It disappears from here once I have the pack. I'll look through "
            "the rest, which can take a few minutes. You can also ask for one:",
            '"send Ben a sticker that says good luck"',
            '"show me ten stickers with cats"',
        ),
        "Tired of a pack? Open your packs, tap it and remove it.",
        "If you use a sticker in a chat yourself, I may suggest it there again, even without the pack.",
    )


def _alerts(chosen: Chosen) -> RichText:
    night, digest = chosen.night, chosen.digest_at
    has_night = night.begins != night.ends
    return paragraphs(
        lines(
            _is_off("The daily list of who's waiting") if digest is None else None,
            None if has_night else _is_off("The quiet time at night"),
            None
            if digest is None
            else f"At {digest}:00 I send you a short list of who's still waiting. If we're in the middle of something, I "
            "hold it back until you've been quiet for 10 minutes. If I miss it, it comes after the night.",
        ),
        f"Between {night.begins}:00 and {night.ends}:00 I only make a sound if something is urgent, or if you've just "
        "asked me something."
        if has_night
        else None,
        "To keep this chat tidy, send /clear, or set Telegram's auto-delete to one day. You won't lose any drafts. Open /inbox, tap the "
        "name and the draft is back.",
        "You can change the hours in the .env file on the computer I run on. Restart me afterwards.",
    )


def _limits(chosen: Chosen) -> RichText:
    return paragraphs(
        "I can't send anything without your tap. I also can't read groups or listen to audio. And I don't know "
        "what was said before you connected me, unless you imported your old chats.",
        "Your chats are stored on the computer I run on. To write a reply, answer you or remember something, I send "
        "Claude the parts it needs, so Anthropic gets those. When I search the web, the search service sees the search "
        "words. A page that I open sees what I ask it for.",
        "If someone deletes a message, I forget it too, but our conversation can still have it until you send /clear.",
        "The people you write with can't see that I'm here, so please tell them.",
        "Which model I use and what I may do, you choose in /settings.",
        "Want me to stay out of a chat? In Telegram, go to Settings, then Chat Automation, and exclude it.",
    )


# In the order in which one reads them. The number of a page is in its buttons.
TOPICS = (
    Topic("Drafts", _drafts, WAITING),
    Topic("Write to someone", _write),
    Topic("Questions", _questions),
    Topic("Files and links", _files),
    Topic("Memory", _memory, ("Open memory", f"{Button.PEOPLE}:0")),
    Topic("Stickers", _stickers, ("Your packs", f"{Button.PACKS}:0")),
    Topic("Alerts and tidying", _alerts, WAITING),
    Topic("Limits and privacy", _limits),
)


class Help:
    def __init__(self, chosen: Chosen, bot_chat: BotChat) -> None:
        self._chosen = chosen
        self._bot_chat = bot_chat

    def show(self) -> None:
        self._front(None)

    def on_open(self, values: list[str], message: int) -> str:
        """The front page, or the topic with this number."""
        if values:
            self._topic(int(values[0]) % len(TOPICS), message)
        else:
            self._front(message)
        return ""

    def _front(self, message: int | None) -> None:
        buttons = [(topic.name, f"{HELP}:{number}") for number, topic in enumerate(TOPICS)]
        rows = [buttons[start : start + 2] for start in range(0, len(buttons), 2)]
        rows.append([("Settings", Button.SETTINGS.value), ("Status", Button.STATUS.value)])
        self._bot_chat.put(MENU, FRONT, rows, message=message)

    def _topic(self, number: int, message: int) -> None:
        """From the last topic, the next one is the first."""
        topic, count = TOPICS[number], len(TOPICS)
        around: Buttons = [
            [
                ("‹", f"{HELP}:{(number - 1) % count}"),
                (f"{number + 1} of {count}", Button.HERE.value),
                ("›", f"{HELP}:{(number + 1) % count}"),
            ],
            TO_HELP,
        ]
        text = lines(title(topic.name), topic.text(self._chosen))
        self._bot_chat.put(MENU, text, [*([[topic.opens]] if topic.opens else []), *around], message=message)
