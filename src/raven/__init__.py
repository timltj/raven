"""The bot of Raven: it talks to Telegram, stores the chats, and only the owner's tap sends. The agent (`raven_agent`) runs
Claude.

Start at `app.py`: it has the loop, connects the features, and says who answers each button.

- The features: `conversation`, `cards`, `memory`, `stickers` and `pages`.
- What they share, from the bottom to the top: `core`, `telegram`, `chats` and `agent`.
- `polling.py` reads what comes from Telegram, and `message_handler.py` stores what is from the owner's chats.
- `settings.py` reads `.env`, and `cli.py` starts all of it.
"""
