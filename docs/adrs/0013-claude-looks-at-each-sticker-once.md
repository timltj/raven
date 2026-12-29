# Claude looks at each sticker once

At first, Claude chose a sticker by its emoji. But ten stickers of a pack can have the same emoji, and "a sticker that says good luck" has none at all.

Now a run looks at the stickers of a pack when the owner gives it to the bot, and writes down in a few words what is on each. For a draft, Claude reads these descriptions and names one sticker. The app finds it in its own store, so it can only be one of the owner's, and shows it above the card.

**A run of its own**, because a run of a chat would look at the pictures again in each chat, and the descriptions are for all chats. So this run may know nothing of any chat. It has only pictures.

**The descriptions are a part of the prompt for a draft**, because that session can open no file. A pack of 120 has about 5,000 tokens of them.

**The conversation looks again.** Since 29 December 2026, it opens the pictures before it recommends a sticker to the owner. A few words leave out how a sticker feels.

**No search and no ranking in code.** Claude reads the list and decides.

**The price:** each pack costs a run, or up to three for a large one. A sticker that a run can't describe after two tries keeps only its emoji. If a pack changes, the bot learns of it only when the owner sends it one of its stickers again. If the owner removes a pack, its descriptions go, so adding it again costs another look.
