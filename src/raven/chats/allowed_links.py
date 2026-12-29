"""Which links Claude may write: in a text about one chat those that the owner or the person wrote there, and in an answer to
the owner those of all chats.

The name of a file counts too, such as "notes.md", which looks like a link."""

from raven.chats.store import ChatStore
from raven.telegram.links import Links


def links_of(chats: ChatStore, chat: int, *from_owner: str) -> Links:
    """`from_owner` is what else they wrote, such as their voice. It holds for the chat as it is now."""
    texts = [*from_owner, *_texts_of(chats, chat)]
    return Links(lambda: "\n".join(texts))


def links_of_all(chats: ChatStore, *others: str) -> Links:
    """The chats are only read if there is a link."""
    return Links(lambda: "\n".join([*others, *(text for chat in chats.all() for text in _texts_of(chats, chat))]))


def _texts_of(chats: ChatStore, chat: int) -> list[str]:
    now = chats.state(chat).card
    card = [*now.bubbles, now.for_owner] if now else []  # The links on it were looked at when it came.
    messages = chats.messages(chat)
    names = [text for each in messages if (file := each.file) for text in (file.name, file.title, file.artist)]
    return [*(each.text for each in messages), *names, *card]
