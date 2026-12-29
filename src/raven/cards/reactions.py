"""A reaction that a card suggests. A bot can't add one in the owner's name, so the owner does it themselves.

The emoji comes from Claude and stands outside of a quote on the card, so it must be one of Telegram's.
"""

from raven.core.emoji import plain

# https://core.telegram.org/bots/api#reactiontypeemoji (read 28 Dec 2026)
ALLOWED = (
    "❤ 👍 👎 🔥 🥰 👏 😁 🤔 🤯 😱 🤬 😢 🎉 🤩 🤮 💩 🙏 👌 🕊 🤡 🥱 🥴 😍 🐳 ❤‍🔥 🌚 🌭 💯 🤣 ⚡ 🍌 🏆 💔 🤨 😐 🍓 🍾 💋 🖕 😈 😴 😭 🤓 👻 👨‍💻 👀 🎃 🙈 😇 😨 🤝 ✍ 🤗 🫡 🎅 🎄 "
    "☃ 💅 🤪 🗿 🆒 💘 🙉 🦄 😘 💊 🙊 😎 👾 🤷‍♂ 🤷 🤷‍♀ 😡"
)


def as_reaction(emoji: str) -> str:
    """The emoji as Telegram has it, or nothing if it can't be a reaction."""
    found = plain(emoji)
    return found if found in ALLOWED.split() else ""
