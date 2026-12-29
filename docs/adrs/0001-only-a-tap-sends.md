# Only a tap sends

A reply in someone's name can't be taken back, and any message can hold a prompt injection for Claude. So nothing goes to a person without the owner's tap on Send. Every call to Telegram passes one gateway, and the tap gives it an approval for exactly the messages on that card.

The gateway refuses every call to a person that has no approval. We didn't make a list of forbidden methods, because it would miss the next method that Telegram adds.

**The price:** the bot can never answer by itself, not even "ok".
