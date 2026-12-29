# Raven

A private assistant for the Telegram chats of one person, the owner. With the Claude Agent SDK it prepares replies, sends one when the owner taps, and answers questions about the chats. The owner is most likely who you talk to. Read `DESIGN.md` before you change code, and use the terms in `GLOSSARY.md`.

## Rules

- **Only the owner's tap sends.** Never send a Telegram message for them: don't press Send, call Telegram or start the bot's sending code, also not for a test.
- **Nothing leaves this folder unasked.** Push, publish or upload only when the owner asks for it. What Git ignores stays out for good: `.env` and all `.env.*` but `.env.sample`, `me/`, `notes/` and `CLAUDE.local.md`. Never add one of them with force. `.env.proxy` has the login of Claude.
- **The repository is about nobody real**: no name, fact, message or time zone of the owner or another person. Tests and examples have made-up people.
- **Tokens and keys** go from the owner straight into `.env`, never into the chat. Never print or commit `.env` or a file that is made from it.
- **Message text stays where it is.** Never commit it, and never print it from the Docker volumes or an export. The folder name of an export can hold its password, so don't print that either. When the owner asks you to look at the traces, read them and tell what you found in your own words.

## Where things are

- `src/raven/` is the bot, which has the Telegram token. `src/raven_agent/` runs Claude in a container of its own, without a token. `src/raven_interface/` is what goes between them: the two import it, and never each other. The proxy in `container/` is the agent's only way out. The first two have a `CLAUDE.md` with the rules that hold only there.
- What Claude is told is text in `src/raven_agent/claude/`. A rule that protects the owner belongs in `raven.md` or `every-card.md`, because a skill can be turned off.
- `./raven` starts, stops and backs up all of it, and is the only way to the Docker volumes. What Raven knows is in `raven-data` (the chats) and `raven-agent` (the conversation and the memory). `raven-traces` has the text of the runs, and is at `http://localhost:5151`.
- The owner sees and changes the memory in their bot chat. `me/` only fills it at the first start of a new installation, so a change there does nothing later. `example/` has the same for a made-up person.
- `./raven backup`, `./raven restore` and `./raven-import look` are for the owner in their own Terminal: the first two ask for a password, and the last one shows names and words. Run another step of `./raven-import` only when the owner asks. The folder and the password of an export go only through its input, never into a command.
- `./raven logs` has no private text. `docs/log.md` says what each code means and what to do. If you need to know which chat a short code is, ask the owner to send `/status` to their bot and tap **Details**, and don't print that answer elsewhere.

## When you change the code

- Here, run the tests of what you changed, `uv run mypy` and `uv run pre-commit run --all-files`. CI runs all tests, also those with Docker, on the pull request, and must be green before a new version goes live.
- Each safety rule in `DESIGN.md` has a test. For a new rule, add one, then break the rule in a copy and see the test fail.
- After a change to the instructions for Claude, the prompt injection tests must run with the real Claude before it goes live: `tests/raven/prompt_injection/real/go.sh`. They cost some of the owner's plan, so ask before each run.
- Before you change the form of a stored file, read `src/raven/core/version.py`.
- For something new in the log, add an event at the end of its area in `core/events.py`, and never change what a code means. A field can only be a number, yes or no, or a word of the program.
- Correct `README.md`, `docs/`, `DESIGN.md` and `GLOSSARY.md` in the same commit. The pictures come from `docs/art/draw.py`: change that, draw them again, and look at them. A decision that was a real choice gets a page in `docs/adrs/`.
- To review a change, read `CODING_STANDARDS.md`.

## When the owner wants a reply, or tells you a fact

Their bot does both, and it knows their voice and their people. Give them the sentence to type there, such as "tell Ben I'm late" or "Mira's cat is called Biscuit". If they want the draft here all the same, ask for what you need to know, and never write a fact about anyone into a file of this folder.
