# A connected bot, and no login as the owner

A script that logs in as the owner could read old messages and groups, and send at any time. Telegram's API terms (1.5) forbid that for AI, and such a login could do everything in the account. So Raven is a connected bot: an official way in, limited to the chats and rights that the owner chooses.

**The price:** no old messages, no groups, and a reply only within 24 hours of the person's last message. An import can bring in old chats once.
