# One session and one memory for each chat

> **Replaced on 28 December 2026** by [one conversation and one memory](0020-one-conversation-and-one-memory.md). What still holds: the session that drafts a reply to a new message knows only that person ([23](0023-a-persons-message-gets-a-side-session.md)).

One session for all chats would be simpler, and could connect what people say. But then a prompt injection in one chat could reach all the others, and one person's secret could end up in a reply to someone else. So each chat has its own folder, session and memory, and a run for a chat can open no other.

A session ends after 50 quiet minutes, because Claude's cache lives for an hour, and reading a long session again costs the full price. What matters is in the memory by then.
