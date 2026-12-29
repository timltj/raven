# Claude runs through the Agent SDK

At first, the app started Claude Code as a command-line program and read its output itself. The usual way in Python is the Claude Agent SDK. It gives typed messages while Claude works, and lets tools and checks be functions of the app. So all runs go through it, and the code for the command line is gone. Two ways would mean that each safety rule has to hold, and be tested, twice.

Since 28 December 2026, Raven uses more of it: its default tools, its memory, its skills and its subagents ([20](0020-one-conversation-and-one-memory.md)), and the engine that it brings. Before, a [sandbox of ours](0005-a-linux-sandbox-around-claude.md) stood around each run. Now [a container](0021-the-agent-has-a-container-of-its-own.md) does.

**The price:** about 20 more packages in the image, and an update of the SDK can change what Claude may do, so its version is fixed. The SDK gives the cost of a whole session, so the app has to work out the part of each run.
