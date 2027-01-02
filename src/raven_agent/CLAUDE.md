# The agent

This file is for whoever changes the code. It is in no image, because Claude in the agent would read it as its own.

Start at `server.py` for the calls of the bot, at `conversation.py` for what the owner types, and at `side_sessions/work.py` for what starts without them. `app.py` puts all parts together, and says who does which kind of work. The tests without Docker use it too.

- **What Claude is told is text in `claude/`**: `raven.md` for the conversation, `every-card.md` for each card, `skills/`, and `side/` for the side sessions. In `raven.md`, `side/draft.md` and `side/learn.md`, a name in braces such as `{name}` is a place that the code fills in, so these three can have no other brace. What the code itself says to Claude, such as the descriptions in `tools.py`, stands beside that code.
- **All that Raven sets in the Agent SDK is in `sdk.py`.** What isn't there is the SDK's default.
- **A stranger's message can start a side session.** So it gets no tool of the SDK and leaves no file. A new kind is a file in `side_sessions/` with its form, and a text in `claude/side/` with its rules.
- **Print only the type and the place of an error**, because its text can quote a chat.
- A tool that the bot has to know by name too is in `raven_interface/tools.py`.
- Test with the made-up SDK in `tests/raven/fake_sdk.py`. Only the tests with Docker use the real one.
