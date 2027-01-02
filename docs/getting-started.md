# Getting started

## What you need

- **Telegram, with a bot of your own.** You connect it to your account under Settings > Chat Automation. This [needs no Telegram Premium](https://core.telegram.org/bots/api-changelog#may-8-2026) since May 2026.
- **Claude, in one of two ways.** Prices are from December 2026.
  - **An API key** from the [Claude Console](https://platform.claude.com). Anthropic's docs [name this way](https://code.claude.com/docs/en/agent-sdk/overview#get-started) for what is built on the Agent SDK, as Raven is. You [pay for what you use](https://platform.claude.com/docs/en/about-claude/pricing): with Claude Sonnet 5.6, $2 for a million tokens in, $10 for a million out, and $10 for 1,000 web searches. In a test with made-up chats, a draft cost less than $0.01, an answer about $0.01, and one with a web search about $0.06. After more than an hour of quiet, the next answer reads the whole conversation again, which can cost much more when it is long. `/clear` makes it short.
  - **The token of your own Claude plan**, such as [Pro for $20 a month](https://claude.com/pricing), **only for your own private use**: your account, on a bot that you run for yourself. The limits of a plan are meant for ordinary, individual use, and a developer may not send the requests of other people through a plan. Read [Anthropic's rules](https://code.claude.com/docs/en/legal-and-compliance#authentication-and-credential-use) before you choose this. What the bot does [counts toward the limits of the plan](https://support.claude.com/en/articles/15036540-use-the-claude-agent-sdk-with-your-claude-plan).
- **A host with Docker and Compose:** your Mac or Linux computer, or a small cloud server. [Where to run it](#where-to-run-it) says what it must have.

## Steps

1. **Make a bot.** In Telegram, open @BotFather, make a bot, and turn on Secretary Mode for it.

2. **Fill in the settings.** In the folder of this repository:

   ```sh
   cp .env.sample .env
   chmod 600 .env
   ```

   Open `.env`, and fill in the first part: the token of your bot, your access to Claude, your first name, your pronouns and your time zone. An API key goes into `RAVEN_CLAUDE_API_KEY`. For the token of your own plan, leave that line empty and use `RAVEN_CLAUDE_TOKEN`, without the "#" before it. [Claude Code](https://code.claude.com/docs/en/overview), which you need only for this, makes the token with `claude setup-token`, and it is [valid for a year](https://code.claude.com/docs/en/authentication#generate-a-long-lived-token).

3. **Write your two texts.** Start from the example of a made-up person.

   ```sh
   mkdir -p me && cp -n examples/*.md me/
   ```

   Then put your own words in both. With the unchanged example, the bot doesn't start, and the import stops before Claude reads anything, because Claude would take the made-up person for you.

   `me/voice.md` says how you write, and `me/facts.md` has facts about you, which go to Claude with every draft. Raven copies both only once, at its first start or in the import. After that, tell the bot what should change.

4. **Bring your old chats**, if you want to: [Start with your old chats](importing-chats.md). It needs Telegram for Mac, and has to happen before the first start.

5. **Start it, and pair your account.** The log shows a code. Send it to your bot. From then on, it obeys only your account, and its welcome leads you through the next steps, up to your first draft.

   ```sh
   ./raven start
   ./raven logs
   ```

6. **Open your chats to the bot.** In Telegram, go to Settings > Chat Automation, connect the bot, and choose the chats that it may read. Give it the right to reply to messages, or there is no Send. With the right to mark messages as read, a chat is marked as read when you send. It uses no other right.

7. **Check it.** Send `/status` to your bot. It says "All good", or what is wrong and what you can do.

8. **Let Telegram tidy the chat.** Open your chat with the bot, tap its name at the top, open the menu with the three dots, and set **Auto-Delete** to one day. It counts for messages from then on.

   You lose no draft: send `/inbox` and tap the name, and it is back. Raven still knows what you said, too.

Git ignores `.env` and `me/`, so neither gets into a commit. `.env` has the token of your bot and your login for Claude, so don't give it to anyone. While Raven runs, a Docker volume has a copy of both, and `./raven stop` deletes it.

## Where to run it

A small cloud server is the better choice, because it is always on. Give it an encrypted disk, and leave no port open but the one for your own login. The bot needs none, and neither do traces.

Your own computer works too, as long as it is awake. On a Mac, the bot keeps it from sleeping, but it still sleeps when you close the lid. Telegram keeps new messages for [24 hours](https://core.telegram.org/bots/api#getting-updates). After a longer break, look at the real chats.

What the host needs:

- **Docker 28 or newer**, with Compose. An older one can't close the way from Claude to the host itself, so `./raven start` refuses it. With firewalld on Linux, take 28.3.3 or newer, because of [a gap](https://docs.docker.com/engine/release-notes/28/#2833) before it. `docker version` shows yours. On a Mac, use a current Docker Desktop.
- **An ARM or Intel processor** with 64 bits.
- **Memory:** the five containers may use up to 3.9 GB together. Without [traces](#traces), there are three, with up to 3 GB. A backup or a restore may use up to 3 GB more while it runs, but only [one with many attachments](importing-chats.md#limits) needs that much.
- **Disk:** a few GB for the images, and more while they are built. Your chats are small, but attachments from an import stay on the disk.

**To move**, make a backup on the old host and restore it on the new one:

```sh
./raven backup
./raven restore <file>
```

The backup is one encrypted file with your chats, the conversation, the memory, the settings, the skills, `me/` and `.env`. Attachments that were opened aren't in it: they come again. [Traces](#traces) aren't in it, and a restore deletes those that are on the new host. You choose its password, with at least 12 signs. On the new host, you need this repository too, and after the restore you type `./raven start` there. Leave the old host off: two bots with the same token take messages away from each other. If you brought your old chats with many attachments, read [what a backup needs](importing-chats.md#limits).

A backup from an older Raven still opens. If it is from before there was one conversation, Raven takes the memory from it and begins a new conversation.

### Go back to an older version

An older Raven doesn't start on newer data. So make a backup before each update. To go back, restore it with the version that made it:

```sh
./raven stop
docker volume rm raven-agent    # deletes the conversation and the memory since the backup
git checkout <the older version>
./raven restore <file>
./raven start
```

A Raven from before there was an agent doesn't know the volume `raven-agent`, so its restore leaves it there. Without the second line, the next update would go on with the memory in it, and not with the one of your backup.

### Open a backup without Raven

You need only Python with the package [`cryptography`](https://cryptography.io), and your password. Do it in an empty folder outside of this one, so that nothing of it can get into a commit. Save this as `open_backup.py`:

<!-- a test runs exactly these lines -->
```python
import base64, getpass, sys
from cryptography.fernet import Fernet
from cryptography.hazmat.primitives.kdf.scrypt import Scrypt

head, _, rest = open(sys.argv[1], "rb").read().partition(b"\n")
key = Scrypt(salt=head.split()[2], length=32, n=2**17, r=8, p=1).derive(getpass.getpass().encode())
open("backup.tgz", "wb").write(Fernet(base64.urlsafe_b64encode(key)).decrypt(base64.urlsafe_b64encode(rest)))
```

```sh
umask 077                        # nobody else can open what comes out
python3 open_backup.py <file>    # asks for the password
tar -xzf backup.tgz
```

`data/` has your chats, `agent/` the conversation, the memory, the settings and the skills, and `host/` has `me/` and `.env`. **Nothing of this is encrypted any more, and `.env` has your tokens.** So delete it when you are done. If the password is wrong or the file is damaged, Python says `InvalidToken`.

## Let Raven open a site

Raven can always search the web. But Claude opens a page only if its site is on your list, and the list is empty at first. To add sites, put a line into `.env`, and type `./raven start`:

```sh
RAVEN_SITES=example.org,*.example.org
```

- `example.org` is only this name. `*.example.org` stands for all names below it, such as `www.example.org`, and not for `example.org` itself. So most sites need both.
- Raven opens them only over `https`.
- If something in the line can't work, the start says so, and what ran before goes on. An address with numbers, a `*` alone, a name twice, and the sites of Anthropic can't be on the list.
- If a page needs a second site, for example because it sends you on to another name, add that one too.

**Each site on the list is also a way out.** A message with a [prompt injection](user-guide.md#the-safety-rules) could make Claude send words from your chats there. So add only sites that you need. Be careful with those where anyone can put up a page or a form, or can see what visitors ask for, and with `*` for them.

## Commands

| In the terminal | What it does |
|---|---|
| `./raven start` | Checks the settings, builds the containers and starts them. If a setting is wrong, it says which, and what ran before goes on. Run it again after a change to `.env` or to the code |
| `./raven stop` | Stops Raven, and deletes its copy of your settings. `.env`, your data and the traces are kept |
| `./raven status` | Shows if the containers run |
| `./raven logs` | Follows the log |
| `./raven import <step>` | [Brings your old chats](importing-chats.md), before the first start |
| `./raven backup`, `./raven restore <file>` | Moves everything but the traces to another host |

| In the bot chat | What it shows |
|---|---|
| `/start` | If you are all set, or which step is next. **Help** leads on to the help |
| `/inbox` | Who's waiting, the urgent ones first. A tap on a name brings the card |
| `/memory` | What Raven remembers about you and about each person. To change something, just type it |
| `/settings` | The model and the effort. What Raven can use, its skills, and if you see what it thinks |
| `/stickers` | The sticker packs that you gave the bot. Tap one to open it in Telegram or to remove it |
| `/status` | "All good", or what doesn't work, what happens to your drafts and what you can do. **Details** has the traces, the last error, and which person a code in the log stands for |
| `/help` | What the bot can and can't do, with examples to type: a page for each of eight topics. It also comes after an unknown command |
| `/clear` | Starts a fresh conversation, deletes the old one, and empties this chat. The drafts that wait, your chats, the memory, the settings and the skills stay |

The commands in the bot chat need no Claude, so they also work when your plan is at its limit. `/memory`, `/settings` and `/clear` need the agent. While it is away, the first two don't work, and `/clear` waits.

**If Raven says that it can't answer right now**, the agent or the proxy may not run. `./raven status` shows it, and `docker logs raven-agent` and `docker logs raven-proxy` say why. Neither has a word of a chat in its log.

To give the bot a pack of stickers, send it one sticker of that pack. That sticker goes from the chat once the bot has the pack, and one message names the packs that you added. If a pack changes later, send one again. Claude looks at each sticker once, up to 50 in a run. In December 2026, 50 stickers cost about $0.21 at the prices of the API. If you remove a pack and add it again, that costs another look. Stickers with a video cost more. The lines `RUN-002` in the log have the real cost.

## Traces

A trace is the record of one run of Claude, such as an answer or a draft. Raven makes one for each run, and [MLflow](https://mlflow.org) shows them on a page that only the computer with Raven can open. They have the real text of your chats, so read [who can open the page](#who-can-read-it).

**To see them,** send your bot a question, so that there is a run. Then open <http://localhost:5151>, choose the experiment **Raven**, and there **Traces**. A click on one opens it. `/status`, then **Details**, says if MLflow answers.

On a server, first type `ssh -L 5151:localhost:5151 your-server` on your own computer, and then open the same address there.

**To turn them off,** put the line `RAVEN_TRACES=off` into `.env` and type `./raven start`. That removes MLflow's containers and deletes all traces. `./raven stop` keeps them. To get back the 1 GB of the image too, type `docker image rm raven-mlflow:local`. To turn them on again, delete the line. The start then loads MLflow, about 300 MB.

To see a trace before you set Raven up, [make one of a made-up chat](../CONTRIBUTING.md#see-a-made-up-trace).

### What is in a trace

- What Claude got, **word for word**: the messages of the chat, what you typed, the memory, how you write, and the facts about you. In the conversation, also what it read in your chats.
- Each step with its time, a summary of what Claude thought, the answer, the tokens and the cost.
- What became of a draft, as the feedback `draft`: `sent`, `changed` or `not used`. If you copy a draft and send it yourself, Raven compares the words.
- The tag `run` is the code that the run has in the log. A run that failed has the tag `failed`, with the reason from the log. To see all of those, search for `tags.failed LIKE '%'`. The correction of the memory after an edit or a deletion has no trace, and neither has a run that went on [at that moment](#how-long-it-stays).
- Of a photo, a sticker or a file that someone attached, there is only the kind, the size and the name. Of what a command printed, there is only the size. What Claude says about it is there as text.

### Who can read it

- **Everyone who uses this computer.** The page has no password. So each account and each program on it can open the page and read your chats there, without your bot or your phone.
- **No other computer in your network**, with a Docker that is [new enough](#where-to-run-it).
- **With Docker Desktop, a program in another container can**, through `host.docker.internal`, if it pretends to ask for `localhost`. So turn traces off beside a container that you don't trust.
- **Claude can't.** Its container has no way to the page, and a test tries it. MLflow can't reach the internet either. So no trace goes to another server, and what the page offers with AI, such as its assistant, reaches no model from here.

### How long it stays

- **30 days.** Then each trace is deleted.
- **What is deleted in a chat goes sooner.** If a message is edited or deleted, all traces that can have its text go, usually within a minute. That takes other traces of the same chat with it, and those of the conversation if it read that chat.
- **Deleted words can come back in a new trace**, as long as [the conversation still knows them](user-guide.md#what-it-remembers).
- **"Forget that" deletes no trace.** To delete all of them at once, [turn traces off](#traces), start, and turn them on again.
- If you remove a sticker pack, all traces go, because nobody knows which ones have its descriptions.
- If MLflow is broken at that moment, the traces go before the next one comes. While Raven is off, nothing is deleted. That happens at the next start.
- **A backup has no traces**, and a restore deletes those on the computer where you do it.

If MLflow is off or broken, Raven works as before, and only those traces are missing. What became of a draft is added later, unless Raven starts again before that.

## Settings

**The model, the effort, the tools and the skills are in `/settings`** in the bot chat. A change there counts from your next message.

All other settings are lines in `.env`, and [`.env.sample`](../.env.sample) has each of them. Without a line, its default counts, and the numbers in these pages are the defaults. A change counts from the next `./raven start`.

No setting can turn off the tap, the gateway or the proxy.


<!-- settings: made from settings.py -->
| Setting | Default | What it does, and what it can be |
|---|---|---|
| `RAVEN_TELEGRAM_TOKEN` | needed | The token of your bot. @BotFather in Telegram gives it to you. Digits, a colon and the rest, without spaces or quotes. |
| `RAVEN_CLAUDE_API_KEY` | needed | An API key from https://platform.claude.com. You pay for what the bot uses. The key alone, without spaces or quotes. |
| `RAVEN_CLAUDE_TOKEN` | in place of `RAVEN_CLAUDE_API_KEY` | The token of your own Claude plan, only for your own private use. `claude setup-token` in Terminal makes it. First read https://code.claude.com/docs/en/legal-and-compliance. The token alone, without spaces or quotes, and not the one of the bot. |
| `RAVEN_NAME` | needed | Your first name, as your friends write it. A name with nothing but letters, spaces, hyphens and apostrophes, up to 40 signs. |
| `RAVEN_PRONOUNS` | needed | Your pronouns. Claude uses them when it writes about you. In the form she/her, he/him or they/them. |
| `RAVEN_TIME_ZONE` | needed | Your time zone, by its name in https://en.wikipedia.org/wiki/List_of_tz_database_time_zones. The name of a time zone, such as Europe/Berlin. |
| `RAVEN_QUIET_SECONDS` | `5` | How many seconds a person must be quiet before Claude writes a draft. A whole number from 1 to 600. |
| `RAVEN_MESSAGES_KEPT` | `200` | How many of the latest messages of a chat are kept at most. A whole number from 20 to 1000. |
| `RAVEN_DIGEST` | `21` | The hour of the digest. It waits until you have sent and tapped nothing in the bot chat for 10 minutes. An hour from 0 to 23, or off. |
| `RAVEN_NIGHT` | `0-8` | The hours in which only an urgent chat makes a sound. Two different hours from 0 to 23, such as 22-7, or off. |
| `RAVEN_TRACES` | `on` | If you can look at what Claude got, did and thought in each run, on a page that only this computer can open. It has the real text of your chats. One of on, off. |
| `RAVEN_SITES` | none | The sites that Claude can open, only over https. It can search the web without them. Each one is also a way out for what is in your chats. A star stands for all names below a site. Names of sites with commas between them, such as example.org,*.example.org, each once and with a dot, and no address with numbers and no site of Anthropic. |
| `RAVEN_LOG` | `DEBUG` | The lowest severity in the log. One of DEBUG, INFO, WARNING, ERROR, CRITICAL. |
<!-- end of the settings -->

**If your plan doesn't have a model,** the bot tells you once. What needs that model waits until you choose another one in `/settings`.
