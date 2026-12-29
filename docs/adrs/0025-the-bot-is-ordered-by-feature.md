# The bot is ordered by feature

Everything about one thing that the owner sees, such as a card or the memory, is in one folder. A feature uses only the shared folders (`core`, `telegram`, `chats`, `agent`), and never another feature. `app.py` connects them, and a test checks it.

The other choice was the order by layer, "ports and adapters": the rules, the use cases, the adapters and the views, each in a folder. Its rules are easy to test, but one change touches all four. The work here starts from a feature ("the card should show..."), for a person and for a coding agent, so one folder has to be enough to read. What is good in the other order is kept inside a feature: tricky rules are plain functions without Telegram and without a disk.

**The price:** what two features need has to go to a shared folder or through `app.py`, also if a direct import would be shorter.
