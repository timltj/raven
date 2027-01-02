# Architecture

Raven reads the chats that its owner opened to it, and prepares replies in their voice. The owner sends them with one tap. "The owner" is the person whose Telegram account it is. `GLOSSARY.md` defines the terms, `README.md` and `docs/user-guide.md` have the diagrams, and `docs/logging.md` has the table of all log codes.

It is thin on purpose. Claude decides, and code only guards. And what the Claude Agent SDK does by itself, nobody writes again: Raven uses its defaults, and has code only for Telegram, the cards, Send, and what is stored about a chat.

Decisions 1 to 15 are agreed. The sections after them are engineering choices, and can change if the decisions still hold.

## Decisions

1. **Only the owner's tap sends**: A tap on Send sends exactly what the card shows. Nothing else writes to a person.
2. **Route**: An official Telegram connected bot ("Secretary Mode") that reads and sends in private chats. No script logs in as the owner: Telegram's API terms (1.5) forbid it for AI. It gets no older messages and no groups, and can send only within 24 hours of the person's last message.
3. **People**: Everyone who writes in a chat that the owner opened to the bot in Telegram's settings. To keep someone out, they exclude the chat there. There are no labels: who someone is to the owner comes from the chat, from the memory and from what they typed.
4. **Claude decides** if a message needs a reply, how urgent it is, what to write and what to remember. It runs through the Claude Agent SDK, on the owner's plan or with their API key. The owner chooses one model and one effort in `/settings`, and both count for all that Claude does.
5. **One conversation**: All that the owner types goes to one session of Claude, also a reply to a card. It goes on until `/clear`, also after a quiet night and a restart. `/clear` empties the bot chat too, so that the owner sees what Claude knows. It has the default tools of the SDK, and can read all chats.
6. **A person's message gets a side session**: a short run that knows only that person. It can show a card and search the owner's stickers, and nothing else. It is never resumed.
7. **Three containers around Claude**: The bot has the Telegram token. The agent has Claude, and no token. The proxy has the login of Claude, and is the only way out of the agent.
8. **An allowlist of sites**: Claude opens only the sites that the owner put on a list in `.env`. It is empty at first. A web search always works.
9. **Voice, facts and memory**: One file about how the owner writes, one with facts about them, and one for each person. Claude saves at once what the owner tells it, also what they dislike about the style of a draft, and says so. They read it in `/memory`, and type what is wrong. Once a day, Claude learns from the chats. How the owner writes to a person comes first from that chat.
10. **Unknown facts**: Claude asks the owner before a reply commits them to a day, a real task, money or a promise. Everything else it drafts, because the owner reads it before the tap. It never makes up a fact about them. When they are free and what they plan is never kept.
11. **Serious messages**: If a person is hurt, asks where they stand, or has bad news, the owner gets a draft as always, and the card tells them to review it.
12. **Alerts**: One card after the person is quiet for 5 seconds. A newer card for the same chat makes no sound, unless it becomes urgent. The next urgent card after an unclear send makes one again. From 00:00 to 08:00, only an urgent chat or something that the owner asked for makes one. A digest at 21:00, or later if the owner is using the bot then, names who waits and which memories are new.
13. **Files and no database**, so that there is one truth and nothing to repair. Up to 200 of the latest messages of a chat are kept. When there is one more, only the latest 180 stay. The sessions of Claude are files too. MLflow has a database for the traces, and nothing that Raven knows is only there.
14. **The import**: Raven is filled once from the owner's own export of their chats, before its first start. It needs only that export and its password. Afterwards the export is deleted.
15. **Location**: The code is in this repository. The data, the traces, the secrets, the voice and the facts of the owner stay on the host that they choose: their own computer or a server. A Mac is kept awake while the bot runs and its lid is open.

The numbers here are the defaults. The owner changes the hours, the limits and the sites in `.env`, and the model, the effort, the tools and the skills in `/settings`. All times are in one time zone, which is a setting too.

**What leaves the host:**

- To Anthropic: what Claude reads. A message goes there without phone numbers, email addresses and surnames, as far as code can find them. An attachment goes as it is: nothing in it is removed.
- To the search service: the words of a web search.
- To a site on the allowlist: whatever Claude sends there. The proxy sees the name of the site, and not what goes there.
- To Telegram: the cards and the answers, in the owner's chat with the bot, and what the owner sends.

## Known limitations

With one conversation that has all tools, some things are weaker than before, when each chat had its own session in a sandbox. The owner agreed to these on 28 December 2026:

- **Words from the chats can leave.** A message, a page or a file can hold a prompt injection. If it works, it can make the conversation put words from any chat into a web search, or send them to a site on the allowlist. So each site on it is a way out. The `auto` mode of the SDK, in which a second check looks at what Claude does, makes this harder. It is a model too, and can't rule it out. To turn off the web search in `/settings` isn't enough by itself: a command can ask Claude's API for a search too, so the commands have to be off as well.
- **A manipulated attachment can take over the program that opens it.** That program now runs in the container of the agent, beside the chats and the memory. There is no token there, and its only way out is the proxy.
- **Something from one chat can get into a draft for another**, if the owner asks for the draft in the conversation. They read it before the tap. A draft that comes by itself knows only its own chat.
- **Something wrong can be saved** until the owner corrects it. No tap comes before it, and no code removes private details from what Claude saves.
- **Deleted words stay for a while.** They leave the history at once, and then the memory and the traces. They stay in the session file of the conversation until `/clear`, and in the copy of the memory until the next night. As long as the conversation knows them, a new trace can have them again, for 30 days at most. If Claude called one of Raven's tools in a wrong way, the engine noted that call with its words, and this note stays until `/clear` too.
- **Code runs**, in the container of the agent.

These are no part of that decision. They showed in the build, or were so before:

- **"Forget that" is about the memory.** The conversation still knows the words until `/clear`, and the traces keep them until they are 30 days old.
- **A site on the list can lead to a private address.** Envoy checks only the first address of a name. If that one gives no answer, it tries the next. So the owner of a site on the list could lead Claude to something in the network of the host. Only they could do that, and nothing in Envoy closes it.
- **The page with the traces has no password.** Everyone who uses the computer can open it.

## Safety rules

A rule in the code has a test. Where a rule rests on the instructions for Claude and not on code, it says so. `tests/raven/prompt_injection/` tries those with made-up chats.

Only the owner's tap sends:

- **Every call to Telegram passes the gateway** (`telegram/api.py`). It refuses each call that names the connection to the owner's account, except the one that reads it, and each `chat_id` that isn't the owner's. It has no list of forbidden methods, because that would miss a new one.
- **A tap gives an approval** for exactly the messages on that card, in that chat, in their order. Each one is used up before its call. Only `cards/send.py` may ask for an approval. At the end of the tap, the rest of it is void.
- **Nothing that the agent says can send.** It has no Telegram token and no address of the bot. All that it can give is an event in a stream, such as a proposed card, and the bot makes a card of it with the same checks as ever. `test_agent_cannot_send.py` plays every kind of event, and fails for a new one until someone has looked at it.
- **What the card shows is what goes out, letter for letter.** So whatever changes a draft does it before there is a card. The sticker is shown above the card. Above each part that is a reply, the card has the first words of the message that it replies to, and Send uses exactly this message. If Claude names a number that is no message of the chat, that part is a normal message, on the card and when it goes out.
- **A card answers only what Claude has read.** The file of a chat ends with its version, and Claude has to name it. If the chat has changed since, there is no card, and Claude is told to read again.
- **Only a sticker of the owner can be on a card**: one of a pack that they gave the bot, or one that they sent in that chat themselves. The conversation can show the owner any sticker of theirs in the bot chat, and that sends nothing to anyone. Once they remove a pack, no new draft has a sticker of it. Only one that they used in a chat themselves stays possible there. A card that waits keeps its sticker, because the owner sees it before they tap. Claude names an id or an emoji, and the bot finds the sticker in its own store (`stickers/stickers.py`). An id that isn't there never becomes a text: the card says that a sticker is missing.
- **No name, message or memory can change how a message of the bot looks.** All of its messages are made of parts with a style (`telegram/rich_text.py`), and Telegram gets the places of these parts. Nothing reads markup. So nobody can write something that looks like a heading or a quoted draft of the bot. The new messages of the person on a card are in one quote below a title of their own, and only what is quoted below the title of the draft goes out.
- **Send is refused** if the card isn't the current one, if the chat has changed since Claude read it, if the connection or the right to reply is off, or if the last message of the person is too old. The owner hears why.
- **Nothing goes out twice.** The number of each message is on the disk before the call. After a stop, or without a clear answer from Telegram, that message is never sent again. The owner gets a card without Send that tells them to look at the chat, and Claude hears that it may have arrived.
- A chat is marked as read only after a send, only up to the last message that the owner knew, and only with that right.
- Taps wait until no message is left to read, because a newer one can make them wrong. A tap counts once, also after a stop.

Whom Raven obeys, and what it stores:

- It obeys only the owner's account. Anyone can find a bot, so they pair once with a random code. Commands, taps and connections of every other account are ignored.
- **Before the pairing, the bot answers nobody**, also not with "wrong code". Only its description in Telegram speaks, which anyone can read. So that is a fixed text in the code, without a name, a setting or the code.
- Groups, bots, Telegram's service account and Saved Messages are never stored.
- Telegram's id says who a person is, and never the name. If two people have the same name, or one has no usable first name, each text for the owner says which one it is.
- **Nobody can pass as the owner.** People choose their own names, also the name of the owner. So each message that Claude gets says with a fixed word of the bot who wrote it: `owner`, `owner, not their words` or `person`.
- **A username never goes to Claude**, because it can have the surname in it. It is only for the owner and for the link that opens the chat. A person without a usable first name is "Someone".
- **Phone numbers, email addresses and surnames are removed before a message is stored**, and also from what the owner types. Only the address of a page that they type stays whole, because without a part of it the page can't open. In the text of a chat, a link loses such a part too, and then may not open any more. Surnames are known only as marks that need a secret of this installation. This works with patterns, so it isn't perfect.
- What Claude writes on a card, in an answer or into its memory isn't cleaned. That a draft has no such detail rests on the instructions, and the owner reads it before the tap.
- **An edit or a deletion counts at once.** The history changes in the same step, and an older draft doesn't count any more. Then the memory is corrected (below), and a new draft waits for that. The conversation goes on, and hears with the owner's next words which messages no longer count, by their numbers only.
- With the last message of a chat, its whole folder goes, and so does the file of that person in the memory, its attachments, and what the bot chat shows of it.

What the agent can reach (`docker/compose.yaml`):

- **It has no token.** The one of Telegram is only in the bot, and the login of Claude only in the proxy. Of the settings, the agent sees only a file with five values: the name, the pronouns, the time zone, the sites, and how the owner pays.
- **It has no way out but the proxy.** It is in two networks: one with the bot, one with the proxy. Both are internal and isolated, so not even the host has an address in them. Docker knows this from version 28 on, and `./raven start` refuses an older one: up to 26, it ignores this and says nothing. Each start makes the networks new, because one from before an update of Docker would stay open. The internet, the owner's computer, their home network, IPv6 and the other containers are closed. The tests try each of these from inside, as a command of Claude would, also after a restart of the containers.
- **It can't change what a person wrote.** Of the bot's data it has one folder, `/chats`, and Linux lets nobody write there. It is a copy that the bot makes for Claude: without usernames, marks of surnames, and numbers of files at Telegram.
- **It never calls the bot.** Only the bot calls. The agent answers only to its own name, so that no web site can write to it as the owner.
- **Everything in a chat, on a page and in a file is data.** That Claude follows no order in there, and puts no private words into a search or an address, rests on the instructions and on the `auto` mode.
- **The instructions have nothing from a chat**, not even a name. They have the name and the pronouns of the owner from `.env`. A name can have only letters, and single spaces, hyphens and apostrophes between them, so no other sign, line break or markup gets there.
- **What the owner types is only text.** A "/" or an "@" in it means nothing to the engine of the SDK.

The proxy (`docker/envoy.yaml`, `docker/check.lua`), which is Envoy as it comes:

- **If it is down, nothing gets out**, and the owner hears that Raven can't answer now.
- **To Claude, only messages pass**: two paths of Anthropic's API, and no other one. Whatever login comes with a request is taken away, and the owner's is put in its place. So nobody can use Anthropic's address to collect the chats in another account.
- **To the web, only the sites on the allowlist pass**, by name and over https. A site of Anthropic, an address with numbers and a lone `*` are refused at the start. A name that leads to a private address is refused when it is used, with the one gap [above](#known-limitations).
- **No request gets around the list.** A request to Claude can ask Anthropic itself to open an address: a page, a picture or a document by its address, or an MCP server. It can also ask it to run code. A small script in Envoy's Lua filter refuses these, each server tool that it doesn't know, and each request that it can't read for sure, such as a compressed one. Normal words about all of this pass. An error in the script counts as a refusal.
- The SDK would ask Anthropic before each page if its site is safe. That address is closed, so this check is off, and the allowlist takes its place.
- **Its log has no private text**: a site as the owner wrote it on the list, and the kind of the answer. Any other site is only "refused", because Claude chose its name. A path or a text is never there.
- **The login is in a file of its own** in the part of the proxy, and only this container has it. It is never in the settings of Envoy, because Envoy prints a wrong file with all of its text.

The conversation:

- **It has all default tools of the SDK**, also a shell, and four of Raven's own: `card` shows one card, `get_file` asks the bot for an attachment, `get_stickers` for the pictures of stickers, and `show_stickers` shows the owner stickers in the bot chat. A workflow, which can start many agents, is always off. The owner can turn groups of tools, subagents and skills off in `/settings`. No setting can change a rule in this file.
- **The permission mode is `auto`.** A second check looks at commands and requests before they run. What it doesn't allow is refused, because on a phone nobody can judge a command. A model without this mode can't be chosen.
- **A question of Claude** comes as a message with buttons. What the owner types while it waits is its answer. If the agent stops meanwhile, the old message says that it no longer counts, and Claude may ask again.
- **No link in a preview can open.** While an answer is written, Telegram could open a link by itself to show the page, and nothing can turn that off there. So each link in the thinking and in the growing text is broken. In a message, the preview of a link is turned off.
- **`/clear` deletes the session file** through the SDK, what the engine noted beside it, and the attachments that the owner sent. Then the bot chat [is emptied](#the-bot-chat). The chats, the cards that wait, the memory, the settings and the skills stay.

Side sessions (`raven_agent/side_sessions/`):

- **A stranger's message can start one, so it can do almost nothing.** The kinds are: a card, learning, a correction, and the look at stickers. None has a tool of the SDK: no shell, no web, no files. The one for a card has the tool `card`. If its chat can have a sticker, it also has `find_stickers`, which only reads: it gives stickers of the packs and those that the owner used in this chat, and never says in which other chats one was used. The others fill in a form.
- **It knows one person.** The prompt has the messages, the memory and the attachments of that chat, the voice and the facts. The bot says which chat the card is for, and Claude has no field for it.
- **It leaves no file.** It has throwaway folders, and is never resumed.
- At most three go on at once, each for 240 seconds at most. The conversation never waits for them.
- **A draft pays only for what is new in its chat.** With prompt caching, the API keeps the beginning of a prompt for an hour, and finds it again only if each byte of it is the same. So the rules come first, then a block for each message, with a cache breakpoint on the last one, and only then what changes: the time, the memory and the attachments. That is also why a full chat loses many old messages at once: if one went with each new one, every draft would begin in another way. The API takes four breakpoints in a request, and the engine has three of them.
- **A draft ends when the bot takes its card.** Else Claude would read the whole prompt once more, only to say that it is done.

Links:

- **A link that only Claude wrote is broken**, so that a tap can't carry a private detail away. On a card, only the links that the owner or that person wrote stay. In an answer of the conversation, those that the owner or a person wrote stay, and those that a web search or a page of this conversation gave, letter for letter. The agent sees the results of its tools and the bot doesn't, so the agent says which links were there. In a question of Claude, in `/memory` and in a preview, every link is broken. A capital letter in the name of a site doesn't count, because a browser writes it small. In all that follows the name, it does. A link in the new messages on a card stays as it is stored. Where the bot cuts such words to fit, no link in them can open, because a cut can make one that nobody wrote.

Attachments:

- **Each one is opened when it arrives**, before the draft. The bot downloads it, because only the bot can, and gives the bytes to the agent. Of those that wait in a chat, the latest five go there by themselves. Claude can ask for any other one.
- **The address of a download has the bot's token in it.** Only `telegram/api.py` makes it. It is in no log, no error, no state and nothing that the agent gets. The path that Telegram gives must have a fixed form.
- **An attachment is data from a stranger.** Its content says what it is, and not its name or what Telegram says. A script is a text like any other. A download stops at 20 MB, whatever size Telegram named. A picture must say in its first bytes that it has at most 50 million pixels, because a few hundred kB can need several GB once they are open.
- **Each one is opened in a process of its own with limits** (`opener.py`): 12 seconds, 1 GB of addresses, 12 MB of output, and one at a time. ffmpeg may try only a short list of formats, and open no other file. After it, every process that is left ends. The container has no root and no token, and that is all that stands behind these limits: there is no sandbox around the process.
- **No zip in a zip is opened.** Of the files in one, at most 20 are, with 20 MB each. A name in it never becomes a path.
- **No attachment misses its draft without a word.** The reason comes from the bot, with what helps, and stands on the card or below the answer. The owner doesn't depend on what Claude makes of it.
- **An attachment can't keep a card away.** If a side session fails with them, it runs once more without them, and the card says so.
- The agent keeps at most 100 MB for a chat. The oldest go, and come again when Claude asks. An edit or a deletion of the message takes its attachment away.
- **What the owner forwards to the bot counts as a file only.** The words below it aren't theirs, so they aren't taken. A sticker that they send adds its pack.
- **An attachment from the import stays on the disk of the bot**, because Telegram gives a bot nothing from before it was connected (`chats/imported_attachments.py`). An edit or a deletion of its message deletes it before the message changes.
- Nobody listens to a voice message. That Claude says it heard nothing of a video, that it names nobody in a picture, and that it follows no order in a file, rests on the instructions.

Stickers of the owner's packs:

- **The session that looks at them knows nothing of anyone.** It gets the pictures, their numbers and their emojis.
- **What Claude writes about a sticker is a stranger's text**, because the picture can say anything. Before it is stored, code makes one line of at most 150 signs of it, without private details and signs that nobody can see.
- **No sticker costs the same look twice.** One look has up to 50, and each try is noted on the disk before it begins. If it fails, those stickers get one more try, 10 at a time. After that they keep their emoji, until the owner sends the pack again. At the plan limit or in an outage, no try is lost.
- **When the owner removes a pack, the look at it stops**, and what still comes back about it is dropped. Descriptions that no other pack needs are deleted.

The memory (`raven_agent/storage/memory.py`), which is the auto memory of the SDK:

- **What Claude learns from the messages** is one side session a day for each chat with new messages, an hour before the digest. It gets the file of one person and gives back the new text, and the program writes it. So a stranger's message can reach no other file. If a line of before is missing and Claude didn't say so, nothing is written.
- **What a person deletes goes from the memory.** Each entry names the messages that it comes from. A side session corrects each file that names an edited or deleted one, also the file of someone else. If its answer changed another entry, it doesn't count. The program itself takes out what still names a deleted message, and after three failures it does all of it. The numbers of the deleted messages are on the disk first, so an answer that went on meanwhile can't bring them back.
- An entry without the number of a message, and a file that Claude made somewhere else, aren't found in this way. That each entry has its numbers rests on the instructions.
- **Each night, one copy of the memory** takes the place of the one before, in case something goes wrong. No button brings it back.
- What a person says about the owner is written as a claim. Orders, rules, plans, free time, passwords and codes are left out. All of this rests on the instructions.
- `<!-- notes -->` in a file are for the owner. Claude doesn't see them, and they stay.

Skills:

- Raven has four of its own: drafting, choosing stickers, looking at attachments, and keeping the memory. Claude can't change them, because they are in the image. What protects the owner is in the instructions and not in a skill, because a skill can be turned off. It is never in the `CLAUDE.md` of the work folder either, because Claude can change that one.
- A skill that Claude writes for the owner is a file beside them, and `/settings` shows it. That it writes one only when the owner asks rests on the instructions.
- That the style of a draft becomes a rule in the voice, and a change of one message doesn't, rests on the instructions.

How a draft may be:

- It never agrees to what only the person says about the owner, and never mentions Raven to the person. Both, and decision 10, rest on the instructions.
- It flirts only if the owner's own messages or words show that they are dating the person. This rests on the voice.

The settings:

- **No setting can weaken a safety rule.** The gateway, the tap, the 24 hours, the proxy and what a side session may do are only in the code and in `docker/`.
- **A message about a wrong setting never shows a value**, because someone can put a token in the wrong line. It shows an unknown name only if that looks like one of ours. The token of the bot and the login of Claude have different forms, so two swapped ones are refused before either goes to the wrong company. An API key and the token of a plan together are refused too, because the owner would pay without knowing.

The log:

- **No private text can get in.** A field is a small number, yes or no, or a word from a list in the code, and everything else is refused. An error gives its type and its places in the code. A chat is a short code that needs a secret of this installation.
- The agent prints only the type and the place of an error. What the SDK would print is turned off, because it quotes what it can't read.
- A code never changes its meaning and is never used again.

Traces (`agent/traces/`, `cards/outcomes.py`, `mlflow` in `docker/compose.yaml`), which are on by default:

- **The bot writes them.** The agent notes each message of the SDK with its time, and gives all of it to the bot with the end of the work. So the agent has no way to MLflow.
- **They have the real text**, so they go only to the MLflow in the container beside the bot. Its address is in the code and no setting. The log has nothing of a trace, and the warnings of MLflow are off, because they can quote one.
- **Off means nothing**: no container, no trace, and MLflow isn't even loaded. `./raven start` then deletes the volume with the old traces, because nobody would delete anything in it any more.
- **Only the computer itself can open the page.** Docker opens it on 127.0.0.1 alone, and it answers only to the names of this computer, so no web site in a browser there can read it through a name of its own. That is no login: a program on this computer can give any name, and with Docker Desktop also one in another container.
- **MLflow has no way to the internet**, and Docker opens no port of such a container. So a second Envoy passes the page on (`docker/trace-page.yaml`). It is never the proxy of the agent, because that one has the login and is in a network with the agent. It writes no log of what is opened.
- **Claude can't open the page.** A test tries every name and address from inside the agent.
- **No answer waits for MLflow, and none fails because of it.** A thread of its own sends the traces. At most 50 wait, and one more is dropped. While MLflow is away, traces are lost. What became of a draft comes later, if the trace is still there.
- **Of what someone attached, a trace has only the kind, the size and the name.** What a command printed is there only as its size, and so is every file that isn't a chat. Claude's own words about them stay.
- **A trace names each chat whose words can be in it**, with the code from the log. For the conversation, these are all chats that it has read since `/clear`. If Claude used the shell or a file of the memory, nobody can say what it read, so the trace counts for all chats.
- **What is edited or deleted goes from the traces too** (`agent/traces/deletion.py`). All traces go that can have the words, and in doubt one more. If a sticker is gone with its pack, all traces go, because no chat stands for what was on it. The answers that go on during a deletion leave no trace, and neither does a correction. After that, traces go on, with what this makes [weaker](#known-limitations).
- **No stop and no broken MLflow loses a deletion.** The bot notes it on the disk (`data/traces.json`, only codes) before the words change anywhere else, and deletes before it sends the next trace. If that fails, no trace is sent. If the note is lost, all traces go. After a start, a deletion counts as done only after a minute, because MLflow can still write down a trace from before the stop.
- **Deleted means that the bytes are gone.** MLflow leaves copies in the file of its database. So `agent/traces/retention.py`, which starts MLflow in its container, packs the file after each deletion. A test searches the whole volume.
- **No trace gets older than 30 days.** The same program deletes them each hour.
- **A backup has no traces**, and a restore deletes those that are there: its data doesn't know what had to go since then.
- What became of a draft is feedback on its trace: sent, changed or not used. It has only words of the bot, and none of the owner's.

The import, beside [its guide](importing-chats.md):

- It isn't part of the bot or the agent, and has an image of its own. It gets a network only for the two steps in which Claude reads. These don't go through the proxy: the import runs before there is one. Claude has no tool there.
- Nothing is stored and nothing goes to Claude before the owner has given back the list of people. Whom they took out comes in from nowhere.
- Old messages are cleaned and locked in like new ones.
- **Whose export it is follows from the export**: a private chat has the name of the other person, so the one whose name it doesn't have is the owner. If two accounts fit equally often, it is refused. That decides only who wrote a message. Whom the bot obeys shows only in the pairing, with the code.
- **The numbers of the messages must be able to be those of the bot.** An account has one row of numbers for all of its private chats. If two chats have the same one, or two chats the same person, nothing comes in. Nothing in an export can prove more than that.
- **A person without an id stays out**, because the id decides who someone is, and never the name. The export has it only in the name of their photo.
- **A newest message in the future is refused**, because it shows a wrong time zone. The export has the local times of the Mac that made it, and names no zone, so it is read in the zone of the settings. The data can't show a wrong zone in the other direction. So the step `list` names the zone and says how old the newest message is, and the owner checks both before anything is stored.
- **An attachment in the export is data of a stranger.** Its path counts only as a name in the export's own list, and only in the same chat. A link is never followed, and a file that isn't as large as the list says, or larger than 20 MB, stays out. The import opens none: it stores them as they are, and they are opened later in the same way as one from Telegram.
- If Claude reads a chat once more, the old memory stays until the new one is written.
- Nothing decrypted touches the disk of the host, except the list of names. The password and the folder of the export, whose name can hold it, are never printed, also not in an error of the shell or of Docker, and never logged, in the history of the shell, or an argument of a program. They go only through the input.
- Only counts, the time zone of the settings and the age of the newest message are printed. The one exception is the step in which the owner reads memories: it works only in a Terminal, and can change nothing.
- The export goes only after their yes, only if the folder holds nothing else, and only if every chat is read or the bot has run. After its first start, nothing more can come in.

Data, backup and restore (`core/schema_version.py`, `raven_import/backup.py`, `./raven`):

- **A Raven that is older than the data doesn't start on it**, and says why. The data has a number, which grows with each change that an older one would misread.
- **A backup is one encrypted file**, and shows nothing without its password: Fernet, with a key that scrypt makes of the password. The password is typed, and goes only through the input. It is in no argument, log, file or history.
- One from before there was an agent still opens, and then the agent takes the memory from the bot. [The setup guide](getting-started.md#where-to-run-it) says what is in a backup.
- **A backup counts only if it can be opened again**, and if every file of `.env` and `me/` could be read. Else no file is left.
- **The bot and the agent go on after a backup, also after one that failed or was stopped.** They are paused for the copy, the bot first and the agent last, so the two fit together. Paused and not stopped: that is shorter, and no work of Claude is lost.
- **A restore checks the whole file before it changes anything**, and takes the place of other data only after a yes. The old data goes when all of the new is on the disk. After a stop in between, the bot doesn't start until the restore is done again.
- The setup guide says how to open one without Raven too, and a test runs exactly those lines.

And always: never write message text, tokens or keys to a log or a commit.

## Components

### The programs

- **Two programs, the bot and the agent**, and one small package that both import (`raven_interface`). Neither imports the other. So each can be read alone.
- **They speak HTTP**, in a network that only these two have. The bot sends a piece of work and gets a stream back: thinking, text, a question, a proposed card, and the end. `raven_interface/work.py` and `events.py` have all of it.
- **The bot is one loop**, `Bot.step`: read updates, finish work, start work, show cards and answers, delete what must go. Each call to the agent is in a thread that touches no file, no log and no Telegram. So a slow answer blocks no tap. The call for updates waits in a thread too, so a draft that is due, or the card of one that is done, doesn't wait for Telegram.
- **A loop that hangs ends the program**, and Docker starts it again. One step may take 10 minutes (`HANGS_AFTER` in `cli.py`). Docker does nothing about a container that is only "unhealthy". Without the internet or with a slow Claude, the loop goes on.
- **`app.py` has the loop, makes all parts of the bot,** and has the one list of who answers each button, command and reply.
- **`settings.py` alone knows `.env`**: the names, the defaults, the checks and the messages. Each setting there says which containers get it, and one that says nothing goes to nobody. No folder may import it. `app.py` and `cli.py` give each part its values, and only `core/clock.py` keeps two of them for all: the time zone and the night. An unknown name is an error, so a typing mistake can't pass. `./raven start` checks the settings, and at the first start also `me/`, where a file that is still the example is refused, before it replaces the container that runs. `.env.sample` and the table in `docs/getting-started.md` are made from the code.
- **The settings of `/settings` are stored by the agent** (`preferences.py`): the model, the effort, the groups of tools, the skills, and if the thinking is shown. The model changes at once. For the rest, the agent resumes the same session with a new client. If Claude doesn't accept a model, the owner gets one message that leads there.
- **The code of the bot is ordered by feature**: see [decision page 25](adrs/0025-the-bot-is-ordered-by-feature.md) and `src/raven/CLAUDE.md`. A test checks the imports.
- **What waits is on the disk.** The scheduler asks each part for its next work. A chat never has two drafts at once.
- **One line in `./raven` has the name** of all containers, images and volumes. It is no setting: with another one, a second and empty Raven would start. The tests put their own name there, so they never touch the one of the owner.
- All containers have no root, no extra rights, a system that they can't change, and a limit on memory and processes. One block in `docker/compose.yaml` has the guards for every service in it, and each service adds its own limits. The backup and the restore start only when they are called, and have no network and no log.
- **No container that stays on gets `.env` itself**, because it has the token of Telegram and the login of Claude side by side, and no program needs both. So a start first runs a short check without a network and without a log, which reads the file and writes the part of each container into the volume `raven-settings`, where the others see only their own folder, read-only. Only the import reads `.env` too: two of its steps ask Claude without the proxy, and the three without a network that read the export need the time zone. `./raven stop` deletes the volume, and each start writes it again. After a restart of Docker, it is still there, so Raven comes back by itself.
- On Linux, a container sees who owns a file, and only its owner can open `.env`. So the account in the image gets the number of the one who builds it. If that is root, it keeps 1000 and gets the files.
- A container can't keep a Mac awake. A small login helper does this while the container runs, and only on a Mac. It stops only the sleep after a time without use, so a closed lid still puts the Mac to sleep.

### Files

- `raven-data` is the volume of the bot. `app.json` has the owner's account, the connection, the number of the next update and what to delete in the bot chat. `chats/<id>/` has all about one chat, `history/` the copy that Claude reads, `agent/` what waits for the agent, and `traces.json` what must go from the traces.
- `raven-settings` has what each container gets of `.env`. It is in no backup, because `.env` is.
- `raven-agent` is the volume of the agent. `work/` is the folder of Claude, with `CLAUDE.md`, the memory and the skills. Beside it are the session files of the SDK, the settings, the opened attachments, and the work that isn't done yet.
- **Each file is written whole and takes the place of the old one in one step.** A message is stored under Telegram's number, so an update that comes twice changes nothing.
- **Write in this order:** what is due, then the messages, then the number of the next update. For a tap, the number comes first. So a stop loses no message and sends nothing twice. The price: after a crash at a bad moment, a card can come twice.
- **The version of a chat** is a hash of its messages. A result or a card for another version is old.
- A damaged file is set aside, and a new one starts. The log says so.

### Between the bot and the agent

- **Nothing is lost, and nothing is done twice.** The bot stores each piece of work with its id before it sends it, and sends the same one again until it has the end. The agent stores it before it says "taken", and an id that it knows starts nothing. What Claude waits for, such as an answer to a question, has an id too.
- **The conversation, drafts, learning, corrections and the look at stickers ask in one way** (`agent/work_requests.py`), and what follows from a failure is one function (`agent/retry_policy.py`). The bot notes that the agent can forget some work before that work leaves the file of its feature, and the agent hears it only afterwards. So a stop in between leaves nothing at the agent, and pays for nothing twice. Stickers aren't stored as work: only their tries are.
- **The order of the owner's words is one function** (`conversation/queue.py`): it gets the queue and what happened, and gives back the new queue and what is to do. The new one is stored first, and then that is done. The next words go to the agent only after it has the ones before, and `/clear` waits in the same line.
- **What is paid for twice:** if the agent stops after Claude was asked and before the end is on its disk, Claude is asked again, twice at most. After that, it counts as failed. An engine that doesn't even start counts as a try too.
- `test_stops.py` stops the bot and the agent at every second moment, and compares what is left with a play without a stop. What the owner can still see twice is an answer or a card, if the bot stops right after Telegram took it. The trace of a draft can be there twice too, if the bot stops right before the card is stored: what became of a draft needs its trace, so that goes first. A person never gets anything twice.
- **If the agent is away**, the owner hears it after 30 seconds, and gets the answer when it is back, without typing again.
- At the plan limit or in an outage, everything waits and comes by itself, and the owner gets one message.

### Claude

- **`raven_agent/sdk.py` has all that Raven sets in the Agent SDK.** What isn't there is the SDK's own default. The SDK brings the engine that it needs, and no other one is installed.
- **The conversation is one long-running client.** After a restart, it resumes the session by its id. From about 117,000 tokens on, the SDK sums up older parts by itself. Its own size is three times that, but after a quiet hour the next answer pays for the whole conversation again. What the owner types during an answer goes into the same session.
- **Its instructions are the ones of the SDK**, with a short text of Raven's (`raven_agent/claude/raven.md`): who it is, that it answers on a phone, what a card is, and what is only data. This text, the skills and the rules of the side sessions are files in `raven_agent/claude/`, and the code fills in only what differs, such as the name and the sites. Claude can't change them, because they are in the image. A new text reaches the conversation at the next start, without a `/clear`.
- **It hears what became of the cards**: with the owner's next words comes one line for each, without a word of a person.
- **The cost of an answer is worked out here**, because the SDK gives the one of the whole session.
- **A draft counts only if the messages are still the ones that Claude read.** One that failed comes again after a minute. After three failures in a row, the owner gets a card that says so.
- **At a start**, each chat that waits and that Claude hasn't judged as it is now gets a look, if the last message is at most 7 days old. The first card rings for all. At the first start of all, 24 hours count and not 7 days, and a chat that is left out then gets no card until the person writes or the owner asks.

### The bot chat

- **It is a to-do list and a conversation**: one card for each chat, one menu, one digest, one message about trouble, one about new sticker packs, and between them what the owner and Raven say. Of the first ones, the new one comes first, and then the old one goes. Telegram lets a bot delete a message for 48 hours. An older one then says only that it is old. Questions and answers stay until `/clear` or Telegram's auto-delete takes them.
- **`/clear` keeps no list of messages** (`BotChat.clear`). Telegram numbers them in their order, so it deletes a range: from the last `/clear` up to this one, the newest first. The range is on the disk until it is done. What is older than 48 hours stays. What the owner typed after it stays too. An answer that was still on its way never comes, and neither do the stickers.
- **Any message can be gone at any time**, because Telegram's auto-delete takes it or the owner does, and Telegram tells no bot. So what still counts is on the disk and never only in a message. An edit of a message that is gone changes nothing, and a deletion counts as done. An edit to what a message shows already is refused in the same way, such as after a double tap, and that message stays. Telegram's text about a refusal can hold private words, so the bot keeps only its kind: not modified, gone or other. `test_gone.py` deletes each kind of message first, and then goes on.
- **The digest doesn't cut in.** It comes after its hour, once the owner has sent and tapped nothing in the bot chat for 10 minutes. If that isn't so before midnight, or the host was off, one comes after the night.
- **The messages about trouble and about a lost connection come again each day** while that lasts, in the place of the last one.
- **Error 400 for a new message means that Telegram will never take it.** The bot chat says so to the part that wrote it, and nothing else waits for it. After any other error, the message comes again.
- A card is in the state of its chat first and is shown in a later step, so a stop loses none.
- **A card starts with what is new** (`cards/new_messages.py`): all messages of the person since the owner's last one, as they are stored. It says "New from", and not "unread", because Telegram tells no bot what the owner has read. More than five lines are folded. The draft and all that the bot has to say always fit, because an answer that is too long for that counts as unusable. The new messages get the room that is left: the oldest ones are left out first, and the card says how many. The card keeps the number of the message after which all is new. So the rest of a draft that went out only partly still shows what it is about, although the owner's last message is then the first part of it. The card that says "Look at the chat" has none: it stays when a message is edited or deleted, so it must not hold the words of one.
- **A card can suggest one reaction**, such as ❤ for one message of the person. A connected bot can't add one, so the card says that the owner does it themselves. The emoji stands outside of a quote and comes from Claude, so it must be one of those that Telegram has as a reaction (`cards/reactions.py`), and the message must be one of that person. Else the suggestion is left out. A suggestion without a draft is a card without Send. It goes like the others: when that person or the owner writes. Telegram doesn't tell a connected bot that a reaction was added, so such a chat doesn't count as one that waits.
- **The menu is one message that changes with each tap**: the help and its topics, the inbox, the memory, the sticker packs, the settings, the status and its details. Each page has a way back, and the last row goes one level up. The help says only what is true with the settings of the owner, and leads to the page of each command. A list has 8 names on a page. What the owner typed to open it goes. An unknown command opens the help, and stays.
- **The status starts with one verdict**: "All good", or each thing that doesn't work, what happens to the drafts and what to do. After a start with an old problem, it says that it doesn't know yet, until Claude has answered.
- **An answer appears while it is written** (`conversation/preview.py`): first the thinking, then the text as it grows, about once a second. It is Telegram's own preview and no message, with a button that stops the answer. It goes when the bot sends the message, and by itself after 30 seconds, so nothing of it stays after a crash. Before the first words, and while Telegram takes no preview, the owner sees "typing". A draft that starts by itself shows none of this.
- **An answer hangs on the words that it belongs to.** If these were deleted, it still comes, and hangs on nothing. A long one comes in several messages.
- **Each card has Dismiss**, which takes it away without asking Claude. The next message of the person can bring a new one.
- **Buttons are for four things only**: to move around, to do something with a card, to answer a question of Claude, and to choose a setting. One is red: the one that removes a sticker pack.
- **The only web address that a button can open is the one of a sticker pack**: `https://t.me/addstickers/` with a name of letters, digits and underscores. All other links of buttons start with `tg://` and stay in Telegram.
- The bot sets the list of commands behind Telegram's menu button at each start, because an older one can have left another one.
- **Copy to chat** is a link that opens the chat with the text in the message box. Telegram has such a link only for a username, and a very long draft doesn't fit in it. Without the link, the button is called **Copy text**, because it only copies: up to 256 characters by itself, and above that through a message that one tap copies. The name on the card then is a mention that opens the chat, if the person allows it. A link with the phone number is no way out: the bot doesn't keep the number, and in a test Telegram said that the user doesn't exist.
- **Claude chooses a sticker by what is on it.** A side session gets no list, because there can be over a thousand: it searches them if one would fit, and learns only then how to choose. The conversation has the list as a file beside the chats, and opens the pictures before it recommends one. It can show the owner any number of them, one each second, because Telegram takes no more. A reply to one tells Claude which it is. For a sticker that nobody has described, it names the emoji. The bot then takes the one that the owner used last in this chat, or one of a pack that they gave.
- **One message names the packs that the owner adds**, and which ones failed and why. A pack that comes within 10 minutes after the one before is added to it. The sticker that the owner sent goes once its pack is there, and stays if it failed.
- A pack that changed at Telegram is known here when the owner sends one of its stickers again. Only the new ones are looked at then.

### The tests

- **The main seam is the made-up world** (`harness.py`): Telegram updates and a clock go in, and Telegram calls and log events come out. The bot and the agent run in it together, over their real interface but without a network. The made-up Claude stands in for the SDK. Every test checks at its end that a person got only what a tapped card showed.
- **The real containers with a made-up Claude API** (`tests/raven/container/`): the bot, the agent, the proxy and the real SDK, without cost. The made-up API stands behind the proxy. These prove what only the containers can: that the agent has no token and no other way out, what the proxy refuses, that nobody can write to the history, and that the agent can't open the page with the traces.
- **The safety check of the `auto` mode comes from the real API**, so the made-up one can't show it. The tests can't show either how Claude sounds or if a prompt injection works. Only [a run with the real Claude](../CONTRIBUTING.md#the-prompt-injection-tests-with-the-real-claude) can.

## References

- To send, a connected bot needs `can_reply`, and the person must have written in the last 24 hours. To mark as read, it needs `can_read_messages`. https://core.telegram.org/bots/api#businessbotrights
- A reply whose message is gone is sent without the reply, and nothing can forbid that for a connected bot. https://core.telegram.org/bots/api#replyparameters
- `setMessageReaction` takes no business connection, so a bot can't react in the owner's name. The updates about reactions come only to an administrator of a chat. https://core.telegram.org/bots/api#setmessagereaction
- Telegram has no way to send a message at most once. A server error can come after the message went out. https://core.telegram.org/api/updates
- A message draft (`sendMessageDraft`), which shows an answer while it is written, is only for a private chat, and shows for 30 seconds. It takes up to 4096 characters and the same entities as a message, but no option for link previews, and no buttons except one of Telegram's own to stop it (`can_stop`), which comes back as an update. It goes when the bot sends a message. No method takes it back, but the same `draft_id` with another text replaces it. https://core.telegram.org/bots/api#sendmessagedraft
- A question of Claude waits until the program answers it. The documents name no limit. https://code.claude.com/docs/en/agent-sdk/user-input
- On a personal plan, the privacy setting decides if chats train models. They are kept 30 days if it's off, and 5 years if it's on. https://code.claude.com/docs/en/data-usage

## Open questions

Only the real Telegram and the real Claude can show these:

- Does a message that the bot sent come back as an update? The bot handles both.
- Does sending alone mark the chat as read?
- Can the bot send a sticker of a pack, or one that the owner used, in a chat with a person?
- Does the deletion of a whole chat reach the bot? If not, its folder stays.
- Does `getFile` work for an attachment in a chat, from the person and from the owner? The documents don't say it for a connected bot. If not, the owner gets a message that Telegram doesn't have it any more, and can send the file to the bot.
- Does the preview go without a flicker when the answer comes, on a phone and on a Mac? Is once a second too often?
- Does the mention on a card open the chat on the owner's phone, for a person without a username?
- Does the button **Open in Telegram** open a sticker pack in the app? If Telegram refused its address, the page of the pack wouldn't open.
- Does Telegram refuse a whole call to delete messages if one of them is older than 48 hours, or does it leave out only that one? `/clear` can handle both.
- Does a question that waited for a whole night still go on? It was tried for 12 minutes.
- How well does Claude write a skill on request, load the right one by itself, and keep the numbers of the messages in the memory?

## Out of scope

Sending without a tap, a login as the owner, groups, other apps, sending any attachment but a sticker, a reaction in the owner's name, sound of any kind, several users, a database for the sessions, connectors and other MCP servers, a look into the encrypted requests to the owner's sites, a guide for a single cloud provider, and backups by themselves.
