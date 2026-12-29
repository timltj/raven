# The Assistant reads all chats, and writes to nobody

> **Replaced on 28 December 2026** by [one conversation](0020-one-conversation-and-one-memory.md), which reads all chats and also writes drafts.

"What did Alex say about the budget?" needs a Claude that can read every chat. That is also the one that a prompt injection would like to reach. So it has tools that only read, and no way to hand over a text for a person. It can only name the chat. The app then takes the owner's own words to the session of that chat, which writes the draft.

If it has read another chat, used the web or got a file from the owner before, the owner confirms the chat with a tap, because a prompt injection could have chosen it.
