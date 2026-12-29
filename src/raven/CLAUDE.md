# The bot

Start at `Bot.step` in `app.py`. Below it, `connect` makes all parts and says who answers each button. For how a message becomes a card, start at `cards/replies.py`.

- **A feature imports only from the shared folders**, and each of these only from the ones before it: `core`, `telegram`, `chats`, `agent`. What a feature needs of another one is a function or a small protocol on its own side, such as `StickersOfOwner` in `cards/stickers.py`, and `app.py` gives it.
- **Work for the agent goes through `Asking`** in `agent/asking.py`: a feature gives it the work and its `Callbacks`. What runs in the thread of the run touches no file and no log. Of Telegram, it may only download.
- **Store first, then do.** The tricky rules are plain functions without a disk and without Telegram: `cards/due.py`, `conversation/queue.py` and `agent/ends.py`. In `cards/send.py`, the order of the steps keeps a message from going out twice.
- **A message of the bot is made of the parts in `telegram/styled.py`**, never of markup, because a name or a message can hold markup too.
- **Only `app.py` and `cli.py` use `settings.py`**, and give each part its values.
- **Two tables are generated.** After a change to a setting of `.env`: `uv run python -m tests.raven.test_settings_table`. After one to `core/events.py`: `uv run python -m tests.raven.core.test_log_table`.
- Test from outside with the made-up Telegram and Claude in `tests/raven/world.py`: a message or a tap goes in, and a card, an answer or a stored file comes out.
