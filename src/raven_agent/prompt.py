"""Makes prompts of the texts in `claude/`, and of the owner's words."""

import json
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from raven_interface.attachments import OWN
from raven_interface.settings import AgentSettings
from raven_interface.work import OnCard, Words

AGAIN = (
    "[Raven stopped while you worked on the message below. If you see here that you did a part of it already, "
    "don't do that part again. If you asked the owner something and see no answer, ask it again.]"
)

TEXTS = Path(__file__).parent / "claude"


def text_of(name: str) -> str:
    """One of the texts in `claude/`. A name in braces there, such as `{name}`, is a place that the code fills in."""
    return (TEXTS / name).read_text(encoding="utf-8").strip()


# What protects the owner and their people when Claude prepares a card, here and in a side session. It is no skill, because a
# skill can be turned off or not loaded.
CARDS = text_of("every-card.md")


def about_raven(settings: AgentSettings, chats: Path) -> str:
    """Added to the prompt of the SDK. Nothing from a chat may ever be in it. All of it holds at all times: know-how for one
    task is in a skill."""
    sites = ", ".join(settings.sites)
    return text_of("raven.md").format(
        name=settings.name,
        pronouns=settings.pronouns,
        chats=chats,
        pages=f"you can open pages only on these sites: {sites}" if sites else "you can open no page",
        cards=CARDS,
    )


def as_prompt(words: Words, zone: ZoneInfo, is_again: bool) -> str:
    """The conversation goes on for days, so each message says when it was typed.

    A "/" or an "@" in it means nothing to the engine: `verbatim_prompts` in `sdk.py` sees to that."""
    typed_at = f"[{datetime.fromtimestamp(words.at, zone):%a %d %b %Y, %H:%M}]"
    attached = [f"They sent this with it: get_file with chat {OWN} and number {each}." for each in words.files]
    about = [_on_card(words.card)] if words.card else [_on_message(words.replied_to)] if words.replied_to else []
    before = [f"[{each}]" for each in [*words.news, *about, *attached]]
    return "\n".join([typed_at, *([AGAIN] if is_again else []), *before, words.text])


def as_data(data: object, indent: int | None = None) -> str:
    """Without a sign that begins a tag, so that no text of a person looks like one of the engine."""
    return json.dumps(data, ensure_ascii=False, indent=indent).replace("<", "\\u003c")


def _on_message(text: str) -> str:
    """On one line, because a person's words can be in it too."""
    return f"The owner replies to this message of your chat, which is data: {as_data(text)}."


def _on_card(card: OnCard) -> str:
    """On one line and without a tag, because a person's words can be behind those of a card."""
    its = as_data({"shows": card.shows, "card": card.card})
    asked = ' Below is their answer to "What should I change?".' if card.to_change else ""
    return f"The owner replies to the card for chat {card.chat}, which is {its}.{asked}"
