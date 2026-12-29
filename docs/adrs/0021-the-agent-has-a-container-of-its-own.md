# The agent has a container of its own

Replaces [5](0005-a-linux-sandbox-around-claude.md), [9](0009-nothing-runs-code.md), [11](0011-strangers-files-open-in-the-second-container.md) and [16](0016-the-tools-of-the-assistant-run-in-the-app.md).

Claude ran in the same container as the Telegram token, so each run needed a sandbox, and Claude got only a few tools. Now the bot and the agent are two containers. The bot has the Telegram token and can send. The agent has Claude, and never sees that token. So Claude can have all tools of the SDK, also a shell, and still can't write to a person. The history of the chats is there only to read. The two networks of the agent are closed to the host too, which needs Docker 28.

The sandbox of the SDK isn't a way to do this: its documentation says that it is no security boundary, and recommends a container.

Attachments are opened in the agent container too, as soon as they arrive, so that a draft knows what is in them. Before, a third container without internet did that.

**The price:** a small interface between the two, which can fail. A manipulated video or zip file could take over the program that opens it, and that program is now beside the chats and the memory. The token of Claude isn't there: it is in the proxy ([22](0022-a-standard-proxy-is-the-only-way-out.md)). The owner chose the simpler way and knows this.
