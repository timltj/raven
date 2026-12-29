# Telegram tidies the bot chat

Questions, answers and notes pile up in the chat with the bot. After a few days, the drafts that still wait are hard to find among them.

So the owner sets Telegram's auto-delete for this chat to one day. Raven has no code that deletes old questions and answers. It removes only what it replaces itself, such as a card for which a newer one came.

We didn't write a tidy-up of our own. It would have to keep a list of every message, decide for each kind how long it stays, and still leave some behind: a bot can delete a message only for 48 hours, and only while it runs.

Since 29 December 2026, the owner can also empty it themselves: see [26](0026-clear-empties-the-bot-chat-too.md).

**What follows from it: any message can be gone at any time,** and Telegram tells no bot. So:

- What still counts is on the disk first, and the message only shows it. A draft that is gone comes back from `/inbox`, and the digest still names the person.
- Every edit, deletion and reply has to cope with a message that isn't there. A test deletes each kind of message first, and then goes on.
- What waits for a yes ends after a day. The note about it says what it was, because the question can be gone.
- A warning comes again each day while its reason lasts.

**The price:** the owner has to set it themselves, because a bot can't do it in this chat. An answer that they want to keep goes too, unless they copy it. And each new kind of message needs a thought about what happens when it is gone.
