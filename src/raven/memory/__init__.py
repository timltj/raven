"""The memory: what Claude knows for longer than a conversation. The agent has the files (`raven_agent/storage/memory.py`), and
here is when the bot asks it to change them, and how the owner sees them.

Start with `learning.py`, which brings the memory up to date once a day.

- `corrections.py`: after an edit or a deletion, what came from that message goes. What it needs of the conversation is the
  protocol `Answers`, and `app.py` gives it.
- `page.py`: `/memory`, only to read. `notes.py` is how an entry looks there.
- `migration.py`: gives the agent the memory of an older Raven or of the import, once.
"""
