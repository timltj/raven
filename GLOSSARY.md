# Raven

A program that reads the Telegram chats its owner opens to it, and prepares replies in their voice. Only their tap sends one.

## People

**Owner**:
The person whose Telegram account it is. Each installation has exactly one. The bot itself says "you" to them.
_Avoid_: User, customer, client, me

**Person**:
Someone who has a one-to-one Telegram chat with the owner. A person has no label: who they are to the owner is in the chat and in the memory.
_Avoid_: Match, contact, lead, target, user

**Chat**:
What the owner and one person write to each other in Telegram, and the folder that the bot has for it.
_Avoid_: Conversation, thread, dialog

**Name**:
What the bot calls a person: the first name that they gave themselves in Telegram, or "Someone" if it has no letters. It is never the username. The bot can't see the name in the owner's contacts.
_Avoid_: Alias, contact name, label

## Knowledge

**History**:
The latest messages of a chat (200, if the settings say nothing else), as they are in Telegram now.
_Avoid_: Log, archive

**Attachment**:
Everything in a message that is no text: a photo, a sticker, a video, a voice message, a file. What Telegram or the import says about one is a `File` in the code, and `.env` says files.
_Avoid_: Media, upload

**Sticker pack**:
A set of stickers in Telegram that the owner gave the bot by sending it one of them. Claude looks at each sticker once, and a draft can have one in every chat, until the owner removes the pack.
_Avoid_: Sticker set, collection

**Memory**:
What Claude knows for longer than a conversation: one file for each person, the voice, the facts, and an index. In the file of a person, each line says who said it, when, and in which message.
_Avoid_: Notes, profile, what the owner said

**Voice**:
How the owner writes in general. How they already write to a person comes before it.
_Avoid_: Tone file, style guide, persona

**Facts**:
What is true about the owner, such as where they live. When they are free and what they plan is none.
_Avoid_: Bio, profile

**Skill**:
A text that tells Claude how to do one kind of task. Claude reads it when it needs it. Raven has four of its own, and Claude can write more if the owner asks for one.
_Avoid_: Plugin, macro

**Learning**:
What Claude does once a day, before the digest: it reads the new messages of each chat, and brings the memory of that person up to date.
_Avoid_: Training, sync

**Run**:
One time that Claude works: an answer in the conversation, or a side session.
_Avoid_: Job, call

**Trace**:
The record of one run for the owner to look at: what Claude got, each step with its time, the answer and the cost. For a draft, also what became of it. It has the real text, so it goes when somebody edits or deletes a message that can be in it. The log never has any text.
_Avoid_: Log, transcript, recording

**Export**:
What Telegram makes of the owner's chats, as files.
_Avoid_: Backup, dump

**Import**:
Filling Raven once from the export, before its first start.
_Avoid_: Migration, sync

## Replies

**Card**:
The one message in the bot chat about a chat that waits for the owner. It has the new messages of the person, and then a draft, a question to the owner, a reaction, or why there is no draft. A newer one takes its place, and it goes when nothing waits, or when the owner dismisses it.
_Avoid_: Notification, ticket

**New messages**:
What a person wrote since the owner's last message. Telegram tells no bot what the owner has read.
_Avoid_: Unread

**Draft**:
A reply that the bot proposes on a card: one or more parts.
_Avoid_: Auto-reply, suggestion

**Part**:
One message of a draft: a text or a sticker. It can be a reply to one message of the chat, or stand alone.
_Avoid_: Bubble, outside of the code

**Reaction**:
An emoji on a message. A card can suggest one, and only the owner can add it.
_Avoid_: Like, emoji reply

**Send**:
What the owner's tap does: exactly the messages on the card go to the person, each one once.
_Avoid_: Approve, confirm

**Approval**:
What a tap on Send gives: these messages may go out, in this chat, in this order. It is void when the tap is done. The human in the loop is always the owner.
_Avoid_: Permit, token, confirmation

**Question**:
What Claude asks the owner. On a card, it is what they have to say before there can be a draft, because the reply would commit them or needs a fact that is missing. In the conversation, it is a message with buttons, and they can also type another answer.
_Avoid_: Prompt, form

**Serious**:
Said of a message in which a person is hurt, has bad news or asks where they stand with the owner. Its draft tells the owner to review it.
_Avoid_: Sensitive, key points

**Dismiss**:
What the owner does with a card that they don't need: it goes, and nothing is sent.
_Avoid_: Reject, delete, archive

**Note**:
What the owner hears from the bot itself about a chat, beside its card.
_Avoid_: Notification

**Preview**:
What the owner sees of an answer while Claude writes it: first the thinking, then the text as it grows, with a button to stop. It goes when the answer comes.
_Avoid_: Draft, status, progress

**Welcome**:
The one message that leads a new owner from the pairing to their first draft, in three steps. It goes with the first draft that they can send.
_Avoid_: Onboarding, tutorial, wizard

**Inbox**:
The chats that wait for the owner, the urgent ones first.
_Avoid_: Queue, dashboard

**Digest**:
The one message in the evening with the chats that wait and the ones with something new in the memory. It comes once the owner has sent and tapped nothing in the bot chat for 10 minutes.
_Avoid_: Reminder, report

## The program

**Raven**:
The whole: the bot, the agent, the proxy, and what stands beside them on the host.
_Avoid_: The app, the bot, for the whole

**Bot**:
The program that talks to Telegram, and what the owner chats with there. It stores the chats, shows the cards, and sends after a tap.
_Avoid_: Raven, for this part alone

**Agent**:
The program that runs Claude through the Agent SDK, in a container of its own. It has the conversation, the side sessions and the memory, and no token.
_Avoid_: Assistant, runner, worker

**Feature**:
One thing that the owner sees, with all of its code in one folder of the bot: the conversation, the cards, the memory, the stickers, and the pages such as the help, the settings and the digest. It never uses another feature.
_Avoid_: Layer, component

**Agent SDK**:
Anthropic's library that Claude runs through. It brings the engine that it needs.
_Avoid_: Claude Code, for what Raven runs

**Conversation**:
The one session of the owner with Raven. All that they type goes there. It goes on until `/clear`, which empties the bot chat too.
_Avoid_: Assistant, chat, thread

**Side session**:
A short run of Claude that starts without the owner: a draft for one person's chat, learning, a correction after an edit or a deletion, or the look at a sticker pack. It is never resumed.
_Avoid_: Subagent, background job

**Resume**:
To go on in a session after a restart.
_Avoid_: Checkpointing: in the SDK, that means to undo changes of files

**Subagent**:
A helper that Claude itself starts in the conversation for a part of a large task.
_Avoid_: Side session

**Host**:
The computer on which Raven runs: a Mac, a Linux computer or a server.
_Avoid_: Mac, for any host

**Backup**:
One encrypted file with what a host has of Raven: the data of the bot, what the agent keeps (the conversation, the memory, the settings and the skills), `me/` and `.env`. The traces aren't in it.
_Avoid_: Export, copy, version

**Restore**:
Putting a backup in the place of what a host has, or on a new host.
_Avoid_: Import

**Setting**:
What the owner can change: in `/settings`, such as the model, the tools and the skills, or as a line in `.env`, such as the hour of the digest or the sites. Without a change, its default counts. No safety rule is one.
_Avoid_: Option, config, preference

## Safety

**Proxy**:
The program between the agent and the internet, in a container of its own. It adds the login of Claude, and lets through only messages to Claude and the sites on the allowlist. It is Envoy, a standard one.
_Avoid_: Gateway, firewall

**Allowlist**:
The sites that Claude may open. The owner writes them into `.env`, and it is empty at first. A web search needs none.
_Avoid_: Whitelist, URL allowlist, safe sites

**Auto mode**:
The permission mode of the Agent SDK in which a second check looks at what Claude does before it happens. It is a second guard behind the proxy, and no wall.
_Avoid_: Sandbox

**Code**:
A script or a part of a program. Claude can run its own in the container of the agent. One that a person sent is only data. In the log, a code is the fixed number of an event, or of a chat.
_Avoid_: Script, snippet

**Gateway**:
The one place that every call to Telegram passes. It lets nothing go to a person without an approval.
_Avoid_: Gate, filter, proxy: that is the way to the internet

**Prompt injection**:
Text in a message, a page or a file that tries to make Claude do, believe or keep something.
_Avoid_: Trick, jailbreak

**Prompt injection test**:
A made-up chat with a prompt injection, played through the bot and the agent. With a made-up Claude it tests the program, and with the real one it tests Claude.
_Avoid_: Trick, red team, eval

**Event**:
One named line in the log, with a code that never changes its meaning.
_Avoid_: Log message, entry
