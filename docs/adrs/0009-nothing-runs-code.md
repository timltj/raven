# Nothing runs code

> **Replaced on 28 December 2026** by [a container of its own for the agent](0021-the-agent-has-a-container-of-its-own.md): Claude can run code there.

At first, Claude could write a script for a question, and one tap of the owner ran it, in a second container without a network, a secret or a chat. But a sandbox is only as good as the system below it, and the tap was a weak guard: on a phone, it is hard to check a script before you tap. For a program that holds someone's chats, that is a large risk for a small gain.

So code was only text, whoever wrote it. The app started only programs of its own, and never gave them a text as a command. The second container stayed for [videos, zip and Office files](0011-strangers-files-open-in-the-second-container.md).

**The price:** Claude does a calculation in its head, and can be wrong. Whoever wants to run a script does that somewhere else.
