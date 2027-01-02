# Claude looks at each sticker once

At first, Claude chose a sticker by its emoji. But ten stickers of a pack can have the same emoji, and "a sticker that says good luck" has none at all.

Now a run looks at the stickers of a pack when the owner gives it to the bot, and writes down in a few words what is on each. For a draft, Claude searches these descriptions and names one sticker. The app finds it in its own store, so it can only be one of the owner's, and shows it above the card.

**A run of its own**, because a run of a chat would look at the pictures again in each chat, and the descriptions are for all chats. So this run may know nothing of any chat. It has only pictures.

**A draft searches the descriptions.** At first, they were a part of its prompt, because that session can open no file. A pack of 120 has about 5,000 tokens of them. But an owner can have over a thousand stickers, and then nearly the whole price of a draft was a list that most drafts never used. So since January 2027, the session has a second tool, `find_stickers`, as a skill is there by its name and read only when it is needed. How to choose a sticker comes with the result too.

**The second tool only reads.** A stranger's message can start the session, so the tool gives nothing that is private: no sticker that the owner used only in other chats, and not that there was one.

**The conversation looks again.** Since 29 December 2026, it opens the pictures before it recommends a sticker to the owner. A few words leave out how a sticker feels.

**The search is simple, and Claude decides.** It counts which words are on a sticker, and gives up to 30. Up to 15 that the owner has sent this person come first, whatever the words are. After three searches it asks for the card, because a session has only a few steps. There are no embeddings and no second model.

**The price:** a draft with a sticker takes one more step, and a search can miss one that a look at the whole list would find. Each pack costs a run, or up to three for a large one. A sticker that a run can't describe after two tries keeps only its emoji. If a pack changes, the bot learns of it only when the owner sends it one of its stickers again. If the owner removes a pack, its descriptions go, so adding it again costs another look.
