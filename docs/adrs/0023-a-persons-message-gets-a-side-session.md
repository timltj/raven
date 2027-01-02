# A person's message gets a side session

There is one conversation, so why doesn't it write the drafts for new messages too? Because then every message of anybody would go straight to the Claude that has a shell, the internet and all chats. Drafts and the owner's questions would wait for each other. And the conversation would fill up with chats that the owner never asked about.

So a new message starts a short session with the same SDK, the same skill and the same memory. It gets one person's messages and memory in its prompt, and can only show a card and [search the stickers for it](0013-claude-looks-at-each-sticker-once.md). It is never resumed. The conversation only hears that there is a card.

We didn't use a subagent, because the conversation would have to start it, and so would have to get each message.

**The price:** two ways in which Raven thinks, where one would be simpler. What the owner said in the conversation counts for a draft only once it is in the memory.
