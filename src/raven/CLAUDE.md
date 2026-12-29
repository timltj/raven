# The bot

Start at `Bot.step` in `app.py`. Below it, `connect` makes all parts and says who answers each button. For how a message becomes a card, start at `cards/replies.py`.

- **A feature imports only from the shared folders**, and each of these only from the ones before it: `core`, `telegram`, `chats`, `agent`. A test checks it. What a feature needs of another one, or of `settings.py`, it gets from `app.py`: a value, a function or a small protocol on its own side, such as `StickersOfOwner` in `cards/stickers.py`.
- **Work for the agent goes through `WorkRequests`** in `agent/work_requests.py`: a feature gives it the work and its `Callbacks`. What runs in the thread of the run touches no file and no log. Of Telegram, it may only download.
- **Store first, then do.** The tricky rules are plain functions without a disk and without Telegram: `cards/draft_policy.py`, `conversation/queue.py` and `agent/retry_policy.py`. In `cards/send.py`, the order of the steps keeps a message from going out twice.
- **A message of the bot is made of the parts in `telegram/rich_text.py`**, never of markup, because a name or a message can hold markup too.
- **Two tables are generated**, and a test fails if one is old. For the settings of `.env`: `uv run python -m tests.raven.test_settings_table`. For `core/events.py`: `uv run python -m tests.raven.core.test_log_table`.
- `tests/raven/harness.py` has the made-up Telegram and Claude: a message or a tap goes in, and a card, an answer or a stored file comes out. A plain function is easier to test by itself.
