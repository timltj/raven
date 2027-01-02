# Raven

A private assistant for the Telegram chats of one person, the owner. With the Claude Agent SDK it prepares replies, sends one when the owner taps, and answers questions about the chats. The owner is most likely who you talk to. `GLOSSARY.md` has the words.

## Rules

- **Only the owner's tap sends.** Never send a Telegram message for them: don't press Send, call Telegram or start the bot's sending code, also not for a test.
- **Nothing leaves this folder unasked.** Push, publish or upload only when the owner asks for it. What Git ignores stays out for good: `.env` and all `.env.*` but `.env.sample`, `me/`, `notes/` and `CLAUDE.local.md`. Never add one of them with force.
- **The repository is about nobody real**: no name, fact, message or time zone of the owner or another person. Tests and examples have made-up people.
- **Tokens and keys** go from the owner straight into `.env`, never into the chat. Never print or commit `.env` or what is made from it, such as the volume `raven-settings`.
- **Message text stays where it is.** Never commit it, and never print it from the Docker volumes or an export. The folder name of an export can hold its password, so don't print that either. When the owner asks you to look at the traces, read them and tell what you found in your own words.

## Where things are

- `src/raven/` is the bot, which has the Telegram token. `src/raven_agent/` runs Claude in a container of its own, without a token. `src/raven_interface/` is what goes between them: the two import it, and never each other. The proxy in `docker/` is the agent's only way out. The first two have a `CLAUDE.md` with the rules that hold only there.
- What Claude is told is text in `src/raven_agent/claude/`. A rule that protects the owner belongs in `raven.md` or `every-card.md`, because a skill can be turned off.
- `./raven` starts, stops and backs up all of it, and is the only way to the Docker volumes. What Raven knows is in `raven-data` (the chats) and `raven-agent` (the conversation and the memory). `raven-traces` has the text of the runs, and is at `http://localhost:5151`.
- The owner sees and changes the memory in their bot chat. `me/` only fills it at the first start of a new installation, so a change there does nothing later. `examples/` has the same for a made-up person.
- `./raven backup`, `./raven restore` and `./raven import look` are for the owner in their own Terminal: the first two ask for a password, and the last one shows names and words. Run another step of `./raven import` only when the owner asks. The folder and the password of an export go only through its input, never into a command.
- `./raven logs` has no private text. `docs/logging.md` says what each code means and what to do. If you need to know which chat a short code is, ask the owner to send `/status` to their bot and tap **Details**, and don't print that answer elsewhere.

## When you change the code

- `docs/architecture.md` has the decisions and the safety rules. It is long: read the part about what you change if you touch a safety rule, or how the programs work together.
- Here, the tests of what you changed and `uv run mypy` are enough, and `uv run pre-commit run --all-files` formats the code. CI runs everything on the pull request, and `main` takes only a green one.
- A new safety rule in the code gets a test.
- If a sentence that protects the owner now tells Claude something else, run the prompt injection tests with the real Claude before it goes live: `uv run python -m tests.raven.prompt_injection.evals.go real`. They cost some of the owner's plan, so ask before each run.
- If you change the form of a stored file, `src/raven/core/schema_version.py` says when its number goes up. Without that, an older Raven can lose data.
- When a behavior changes, search all documents, the help page and the comments for its old words and numbers, and correct what would now mislead. `docs/art/draw.py` draws the pictures.
- A decision gets a page in `docs/adrs/` if it is hard to reverse, surprising, and had a real alternative.
- `CODING_STANDARDS.md` is for a review.

## When the owner wants a reply, or tells you a fact

Their bot does both, and it knows their voice and their people. Give them the sentence to type there, such as "tell Ben I'm late" or "Mira's cat is called Biscuit". If they want the draft here all the same, ask for what you need to know, and never write a fact about anyone into a file of this folder.
