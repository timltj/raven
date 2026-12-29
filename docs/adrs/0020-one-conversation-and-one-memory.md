# One conversation and one memory

Replaces [4](0004-one-session-and-memory-for-each-chat.md), [7](0007-the-assistant-reads-all-and-writes-to-nobody.md) and [10](0010-a-new-memory-waits-for-a-red-button.md).

Each chat had its own session, and the Assistant had another one. That kept the chats apart, but the owner talks to one bot. When they answered a card and then asked about it, a Claude answered that knew nothing of the card. After 50 quiet minutes, all of them forgot everything.

So everything that the owner types goes to one conversation, which goes on until they send `/clear`. It reads all chats and all memories as files, only when it needs them, and it also writes the drafts that the owner asks for. The SDK sums up older parts by itself. The memory is the one of the SDK too: an index that is always loaded, and one file for each person. Claude saves what it hears at once, and says so.

**The price:** something from one chat can get into a draft for another. The owner reads each draft before the tap. Something wrong can be saved until the owner corrects it. And when somebody deletes a message, the words stay in the session file until `/clear`. We could end the conversation at each deletion, but then other people would decide when Raven forgets.
