# The tools of the Assistant run in the app

> **Replaced on 28 December 2026** by [a container of its own for the agent](0021-the-agent-has-a-container-of-its-own.md). Claude reads the chats as files there, with the tools of the SDK.

[The Assistant](0007-the-assistant-reads-all-and-writes-to-nobody.md) looked up chats with four tools. At first they were a program of their own in a sandbox: Linux let it open the folder of the chats and write nothing. That needed two pipes, and a small server for the protocol. With the [Agent SDK](0015-claude-runs-through-the-agent-sdk.md), a tool is a function of the app: plain Python that a test can call.

**The price:** Linux no longer guaranteed that the tools only read. They ran where the token and all files of the app are, so our code had to guarantee it, and a test in which Python itself reports each change. A mistake in a tool was worse than before.
