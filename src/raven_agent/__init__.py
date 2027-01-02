"""The agent: the program that runs Claude through the Agent SDK. It has the one conversation with the owner, and works
in a container of its own, without the Telegram token. The bot asks it for work over HTTP (`raven_interface`).

- `__main__.py` starts it, with the settings that `raven_interface` reads. `app.py` puts its parts together, `server.py` has
  the calls, and `jobs.py` keeps the work with its events.
- `claude/` has the texts that Claude is told. `raven.md` says who Raven is and what protects the owner, `every-card.md`
  has the rules for each card, `skills/` has our skills, and `side/` the rules of each side session. `prompt.py` fills in
  what differs, and `skills.py` finds the skills.
- `sdk.py` has all options of the SDK, and `tools.py` our own tools. `preferences.py` is what the owner chose in `/settings`.
- `conversation.py`: the conversation. `event_stream.py` makes events from its messages, `trace.py` notes them for the
  trace, and `web_links.py` the links that the web gave.
- `side_sessions/`: the side sessions, with a file for each kind.
- `storage/`: the memory, the attachments, and what opens them.
"""
