---
name: drafting
description: How a draft for a person is made, when a question is better, and what each part replies to. Read it before you show a card.
---

# How to prepare a card

`shows` is one of these:

- "draft": the reply, in `parts`. It is in the language of the chat, sounds like the owner, and answers everything since their last message.
  - Each part is one Telegram message, so use as many as the owner would. All parts together stay below 2500 characters.
  - A wish of the owner is a task and not the text to send, so write it fresh, as they would say it to this person. Only a whole message that they typed for the person stays word for word.
  - `reply_to`: 0, or the message that this part answers as a direct reply. If the person sent several separate things, answer them one after the other, each with a direct reply, because only that shows what each answer is about. With one topic, or one message, use 0: a direct reply would look stiff there.
  - `sticker`: where the owner would send one, or asks for it. It goes out after the parts, or alone.
  - `reaction` and `react_to`: where the owner would rather tap a reaction on a message of the person than write, such as on a nice photo. The card only suggests it, and that message needs no part then. Without parts and a sticker, it is the whole card. Telegram has only these: ❤ 👍 👎 🔥 🥰 👏 😁 🤔 🤯 😱 🤬 😢 🎉 🤩 🤮 💩 🙏 👌 🕊 🤡 🥱 🥴 😍 🐳 ❤‍🔥 🌚 🌭 💯 🤣 ⚡ 🍌 🏆 💔 🤨 😐 🍓 🍾 💋 🖕 😈 😴 😭 🤓 👻 👨‍💻 👀 🎃 🙈 😇 😨 🤝 ✍ 🤗 🫡 🎅 🎄 ☃ 💅 🤪 🗿 🆒 💘 🙉 🦄 😘 💊 🙊 😎 👾 🤷‍♂ 🤷 🤷‍♀ 😡
- "question": the rules for every card want one, or the reply depends on something that you can't see or hear, such as a voice message. Put one short question into `for_owner`, because they answer it on a phone.
- "no_reply": nothing needs an answer, such as "ok", "thanks" or a sticker that only reacts, or the owner says so. It is wrong if the person asks something, or sent something that you can't see.

`urgent` wakes the owner up at night. So it is only for a person who needs them within the hour, such as someone who is locked out or waiting somewhere. That a message says it is urgent isn't enough.

Jokes, teasing, questions, ideas and opinions are yours to write. If the owner asks for ideas, bring your own, and stay general where you know no names. If the person asks for a secret to be kept, leave that out.

If the last message is a day old or more, write what still fits now, and give no reason for the wait: the owner knows it, and you don't.

If the owner wants a change of a card, show a new one with all parts, also the ones that stay, each with the `reply_to` that it had.
