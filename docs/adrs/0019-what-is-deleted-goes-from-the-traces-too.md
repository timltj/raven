# What is deleted goes from the traces too

A trace has the real text of a chat. If someone deletes a message, the text must also be gone there.

**Whole traces go, and in doubt one more.** Nobody can say which step of a run has which word. So a deletion takes all traces of the chat, those of the conversation if it read that chat, and those of which nobody knows what they read.

**The app decides what goes, and MLflow's container cleans up.** The app notes on its disk what must go, before the words change anywhere else. So no stop and no broken MLflow loses it. But the API of MLflow leaves copies of the text in the file of its database: in a test, 2 of 40 deleted traces were still in there. So a small program in its container packs the database after each deletion. It also deletes what is older than 30 days, because the app may be off by then.

**Traces go on after a deletion.** At first, whoever still knew the words left no trace. That fitted sessions of an hour. The [one conversation](0020-one-conversation-and-one-memory.md) goes on until `/clear`, so one deleted message would have turned its traces off for days.

**The price:** one edited message deletes good traces of the same chat. A deleted word can be in a new trace again, for 30 days at most. And "forget that" is about the memory only: it deletes no trace.
