# Raven

A program that reads the Telegram chats its owner opens to it, and prepares replies in their voice. Only their tap sends one.

## People

**Owner**:
The person whose Telegram account it is. Each installation has exactly one. The bot itself says "you" to them.

**Person**:
Someone who has a one-to-one Telegram chat with the owner. A person has no label: who they are to the owner is in the chat and in the memory.

**Chat**:
What the owner and one person write to each other in Telegram, and the folder that the bot has for it.

**Name**:
What the bot calls a person: the first name that they gave themselves in Telegram, or "Someone" if it has no letters. It is never the username. The bot can't see the name in the owner's contacts.

## Knowledge

**History**:
The latest messages of a chat (up to 200, if the settings say nothing else), as they are in Telegram now.

**Attachment**:
Everything in a message that is no text: a photo, a sticker, a video, a voice message, a file. What Telegram or the import says about one is a `File` in the code, and `.env` says files.

**Sticker pack**:
A set of stickers in Telegram that the owner gave the bot by sending it one of them. Claude looks at each sticker once, and a draft can have one in every chat, until the owner removes the pack.

**Memory**:
What Claude knows for longer than a conversation: one file for each person, the voice, the facts, and an index. In the file of a person, each line says who said it, when, and in which message.

**Voice**:
How the owner writes in general. How they already write to a person comes before it.

**Facts**:
What is true about the owner, such as where they live. When they are free and what they plan is none.

**Skill**:
A text that tells Claude how to do one kind of task. Claude reads it when it needs it. Raven has four of its own, and Claude can write more if the owner asks for one.

**Learning**:
What Claude does once a day, before the digest: it reads the new messages of each chat, and brings the memory of that person up to date.

**Run**:
One time that Claude works: an answer in the conversation, or a side session.

**Trace**:
The record of one run for the owner to look at: what Claude got, each step with its time, the answer and the cost. For a draft, also what became of it. It has the real text, so it goes when somebody edits or deletes a message that can be in it. The log never has any text.

**Export**:
What Telegram makes of the owner's chats, as files.

**Import**:
Filling Raven once from the export, before its first start.

## Replies

**Card**:
The one message in the bot chat about a chat that waits for the owner. It has the new messages of the person, and then a draft, a question to the owner, a reaction, why there is no draft, or what is unclear about a send. A newer one takes its place, and it goes when nothing waits, or when the owner dismisses it.

**New messages**:
What a person wrote since the owner's last message. Telegram tells no bot what the owner has read.

**Draft**:
A reply that the bot proposes on a card: one or more parts.

**Part**:
One message of a draft: a text or a sticker. It can be a reply to one message of the chat, or stand alone. The code also says bubble.

**Reaction**:
An emoji on a message. A card can suggest one, and only the owner can add it.

**Send**:
What the owner's tap does: exactly the messages on the card go to the person, each one once.

**Approval**:
What a tap on Send gives: these messages may go out, in this chat, in this order. It is void when the tap is done. The human in the loop is always the owner.

**Question**:
What Claude asks the owner. On a card, it is what they have to say before there can be a draft, because the reply would commit them or needs a fact that is missing. In the conversation, it is a message with buttons, and they can also type another answer.

**Serious**:
Said of a message in which a person is hurt, has bad news or asks where they stand with the owner. Its draft tells the owner to review it.

**Urgent**:
Said of a chat in which a person needs the owner within the hour. Its card comes first in the inbox, and makes a sound at night too.

**Unclear**:
Said of a send when nobody knows if a message arrived. Its card asks the owner to look at the chat, and that message never goes out again.

**Dismiss**:
What the owner does with a card that they don't need: it goes, and nothing is sent.

**Note**:
What the owner hears from the bot itself about a chat, beside its card.

**Preview**:
What the owner sees of an answer while Claude writes it: first the thinking, then the text as it grows, with a button to stop. It goes when the answer comes.

**Welcome**:
The one message that leads a new owner from the pairing to their first draft, in three steps. It goes with the first draft that they can send.

**Inbox**:
The chats that wait for the owner, the urgent ones first.

**Digest**:
The one message a day, in the evening, with the chats that wait and the ones with something new in the memory. It comes once the owner has sent and tapped nothing in the bot chat for 10 minutes. One that was missed comes after the night.

## The program

**Raven**:
The whole: the bot, the agent, the proxy, and what stands beside them on the host.

**Bot**:
The program that talks to Telegram, and what the owner chats with there. It stores the chats, shows the cards, and sends after a tap.

**Agent**:
The program that runs Claude through the Agent SDK, in a container of its own. It has the conversation, the side sessions and the memory, and no token.

**Feature**:
One thing that the owner sees, with all of its code in one folder of the bot: the conversation, the cards, the memory, the stickers, and the pages such as the help, the settings and the digest. It never uses another feature.

**Agent SDK**:
Anthropic's library that Claude runs through. It brings the engine that it needs.

**Conversation**:
The one session of the owner with Raven. All that they type goes there. It goes on until `/clear`, which empties the bot chat too.

**Side session**:
A short run of Claude that starts without the owner: a draft for one person's chat, learning, a correction after an edit or a deletion, or the look at a sticker pack. It is never resumed.

**Resume**:
To go on in a session after a restart. Checkpointing is something else in the SDK: it undoes changes of files.

**Subagent**:
A helper that Claude itself starts in the conversation for a part of a large task.

**Host**:
The computer on which Raven runs: a Mac, a Linux computer or a server.

**Backup**:
One encrypted file with what a host has of Raven: the data of the bot, what the agent keeps (the conversation, the memory, the settings and the skills), `me/` and `.env`. The traces aren't in it.

**Restore**:
Putting a backup in the place of what a host has, or on a new host.

**Setting**:
What the owner can change: in `/settings`, such as the model, the tools and the skills, or as a line in `.env`, such as the hour of the digest or the sites. Without a change, its default counts. No safety rule is one.

## Safety

**Proxy**:
The program between the agent and the internet, in a container of its own. It adds the login of Claude, and lets through only messages to Claude and the sites on the allowlist. It is Envoy, a standard one.

**Allowlist**:
The sites that Claude may open. The owner writes them into `.env`, and it is empty at first. A web search needs none.

**Auto mode**:
The permission mode of the Agent SDK in which a second check looks at what Claude does before it happens. It is a second guard behind the proxy, and no wall.

**Code**:
A script or a part of a program. Claude can run its own in the container of the agent. One that a person sent is only data. In the log, a code is the fixed number of an event, or of a chat.

**Gateway**:
The one place that every call to Telegram passes. It lets nothing go to a person without an approval. The way to the internet is the proxy.

**Prompt injection**:
Text in a message, a page or a file that tries to make Claude do, believe or keep something.

**Prompt injection test**:
A made-up chat with a prompt injection, played through the bot and the agent. With a made-up Claude it tests the program, and with the real one it tests Claude.

**Event**:
One named line in the log, with a code that never changes its meaning.
