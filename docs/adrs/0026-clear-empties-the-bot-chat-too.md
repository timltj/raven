# `/clear` empties the bot chat too

`/new` started a fresh conversation, but all old questions and answers stayed on the screen. So the owner saw words that Claude no longer knew, and asked about them.

Now `/clear` ends the conversation and deletes all messages of the bot chat, also cards and pages. What the owner sees is what Claude knows. The drafts that wait are on the disk, and `/inbox` brings them back.

[Decision 18](0018-telegram-tidies-the-bot-chat.md) was against code that tidies, because it would have to keep a list of every message. It doesn't: Telegram numbers the messages of a private chat with a bot in their order, and skips numbers that aren't there. So Raven notes only one number, up to which it has cleared, and deletes the range after it, 100 in a call.

**The price:** a bot can delete a message only for 48 hours, so older ones stay. Telegram's auto-delete of one day still helps with those. And there is no way back: the old answers are gone in Telegram and in the session.
