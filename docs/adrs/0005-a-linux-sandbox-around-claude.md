# A Linux sandbox around each run of Claude

> **Replaced on 28 December 2026** by [a container of its own for the agent](0021-the-agent-has-a-container-of-its-own.md), whose only way out is [a proxy](0022-a-standard-proxy-is-the-only-way-out.md).

Claude Code has permission rules of its own. But they are part of the program that a prompt injection tries to misuse, and they change between versions. So each run also starts in a sandbox made with Landlock, a part of Linux that no program can undo from the inside. Each run first proves that a closed file is closed. If the sandbox doesn't hold, nothing starts, and no setting can turn it off.

**The price:** it needs Linux, so on a Mac it runs only in Docker. The sandbox can't close the whole network, because Claude Code needs it.
