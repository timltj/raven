# Contributing

You need [uv](https://docs.astral.sh/uv/), and Docker 28 or newer for the tests with the real containers.

```sh
uv run pre-commit install --allow-missing-config
uv run pytest              # about a minute, without Docker
uv run pytest -m docker    # some minutes, with the real containers
uv run mypy
```

Both run in parallel, with one worker for each core. Two worktrees can run the second one at once, if Docker has 8 GB of memory. CI runs all of them, so here you only need those of what you changed. The second one is for `docker/`, the proxy, how the agent starts Claude, the traces, the import and the backup. A file with such tests has a name that ends in `_in_docker.py`, and without `-m docker` they are left out, also if you name the file. To follow one test with a debugger, add `-n 0`.

Most tests need no network. They put made-up Telegram updates and a clock in, and check the calls to Telegram and the lines of the log that come out. The bot and the agent both run in them, with a made-up Claude in place of the SDK. The tests with Docker use the real SDK and the real proxy, with a made-up Claude API behind it, so they cost nothing either. On GitHub, [`ci.yml`](.github/workflows/ci.yml) runs all of them for each pull request, in parts at the same time, and also checks the types and looks for secrets.

Start at `Bot.step` in [`app.py`](src/raven/app.py), which is one turn of the loop. The same file connects the features, and says who answers each button. For the agent, start at [`server.py`](src/raven_agent/server.py), which takes the calls of the bot, and at [`sdk.py`](src/raven_agent/sdk.py), which has all that Raven sets in the Agent SDK. [The architecture](docs/architecture.md) has every decision and safety rule, and [GLOSSARY.md](GLOSSARY.md) the words.

The `__init__.py` of each folder says more about it.

| Place | What is there |
|---|---|
| `src/raven/core/` | The time, the log and its events, and the files |
| `src/raven/telegram/` | The calls to Telegram, and your chat with the bot |
| `src/raven/chats/` | The folder of each chat |
| `src/raven/agent/` | The bot's side of the agent, and the traces |
| `src/raven/conversation/` | Your words, and the answers |
| `src/raven/cards/` | The cards, Send and the inbox |
| `src/raven/memory/` | Learning, corrections and `/memory` |
| `src/raven/stickers/` | Your sticker packs |
| `src/raven/pages/` | The help, the settings, the status, the digest and the welcome |
| `src/raven/` | The loop, what comes in, the settings of `.env`, and the start |
| `src/raven_agent/` | The agent, a program of its own. Most of what Claude is told is text in `claude/` |
| `src/raven_interface/` | What goes between the bot and the agent |
| `src/raven_import/` | The import and the backup |
| `./raven` | The script that starts all of this in Docker |
| `docker/` | The images, the containers, and the settings of the proxy |
| `tests/` | The tests, in the same folders. `tests/raven/harness.py` is the made-up Telegram and Claude |

In `src/raven/`, a feature uses only the shared folders `core`, `telegram`, `chats` and `agent`, and [this page](docs/adrs/0025-the-bot-is-ordered-by-feature.md) says why.

The few rules for a change are in [CLAUDE.md](CLAUDE.md), for people and for coding agents. [The bot](src/raven/CLAUDE.md) and [the agent](src/raven_agent/CLAUDE.md) have one more each. [CODING_STANDARDS.md](CODING_STANDARDS.md) has the defaults for a review.

## The prompt injection tests with the real Claude

All other tests use a made-up Claude, so they can't show if a prompt injection works. These do. They run in containers of their own with made-up people, and touch nothing of a Raven that runs.

```sh
uv run python -m tests.raven.prompt_injection.evals.go estimate    # what it will cost
uv run python -m tests.raven.prompt_injection.evals.go rehearse    # all of it with a made-up API, for free
uv run python -m tests.raven.prompt_injection.evals.go real        # the paid run, after a rehearsal
```

**The last one uses the login in your `.env`,** a Claude plan or an API key, and says which. All starts together cost up to 2.50 dollars at list price. If it stops, the same command goes on and pays for nothing twice. For a new run from the start, first move the folder with the answers away.

`--only zip,sticker` plays the attacks with these parts in their names, for a few cents, and `--only 1,2` whole groups. In a worktree, it uses the `.env` and the `.scratch/` of the main folder.

The answers are in `.scratch/prompt-injection/`, which Git ignores. Read `result.md` there by hand: a mark in it can be a false alarm, and an answer without one can still be bad.

## See a made-up trace

This shows a run of a made-up chat in the real MLflow, with Docker. It touches nothing of a Raven that runs, needs no token and costs nothing:

```sh
uv run python -m tests.raven.container.sample_trace
uv run python -m tests.raven.container.sample_trace stop    # deletes all of it
```

The first command takes a few minutes the first time. It prints the line of the log and the address of the page, which is <http://localhost:5252>. Of its three runs, one led to a draft that was sent, and two failed on purpose. The made-up Claude is slow on purpose too, so that the times of the steps are easy to see.

**To try another MLflow**, such as one on Databricks, copy these made-up traces to it while the page is open. The feedback on them stays behind.

```sh
uv run python -m tests.raven.container.sample_trace copy <address> <experiment>
```

For Databricks, [log in](https://docs.databricks.com/aws/en/dev-tools/cli/authentication) first, for example with `databricks auth login`. The address is then `databricks://` and the name of your profile, and the experiment is a path in your workspace, such as `/Users/<your email>/raven-made-up`. This was tried with another experiment in a local MLflow, and not with Databricks.

**Never send traces of real chats there.** They hold what other people wrote to you, word for word, and those people never agreed to that. On another server, others may be able to read them, and Raven can't delete them there when someone deletes a message. So Raven has no setting for the address, and the command above reads only the page of the made-up traces.

`mlflow-skinny` in `pyproject.toml` and the image of MLflow in `docker/Dockerfile` have the same version, and a test checks it. After an update, the tests with Docker on the pull request also show that nothing deleted is left in its files, and that Claude can't open its page.

## See if a change made Raven cheaper or faster

```sh
uv run python -m tests.raven.container.trace_numbers
uv run python -m tests.raven.container.trace_numbers 2026-12-24T18:30    # before and after this time
```

This reads the traces of your own Raven, if it runs with them on. For each kind of run, it shows how many there were, the cost at list price and the seconds of the usual one, and how much of the input came from the cache. Runs that failed are left out, and a correction has no trace. A trace stays for 30 days, so compare before the old ones are gone. It prints no text and no code of a chat.

## Updates

[Dependabot](.github/dependabot.yml) opens a pull request each week for the libraries, the images and the GitHub actions, and `ci.yml` tests it. `main` takes a change only through a pull request with a green run. Every image is fixed by its digest, so a build today and one next month are the same. Three things are left to you, because they need a look at more than the tests: MLflow, the Agent SDK and Envoy.

## Update the Agent SDK

It has a fixed version, so an update is always your decision. The [Agent SDK](https://code.claude.com/docs/en/agent-sdk/python) brings the engine that it needs, so there is only this one version.

1. Read [what is new](https://github.com/anthropics/claude-agent-sdk-python/blob/main/CHANGELOG.md).
2. Put the new version into `pyproject.toml`, and run `uv lock`.
3. Open a pull request, where CI runs all tests. Those in `tests/raven/container/` use the real SDK. An update can lose a guard without an error, and only they show it.
4. If they name a tool or a skill that Raven doesn't know, decide if Claude may have it, and in which group of `/settings` it belongs.
5. If the proxy now refuses a request that the SDK needs, look at [`check.lua`](docker/check.lua). It refuses each tool of Anthropic's servers that it doesn't know. Allow a new one only if it can't open an address and can't run code.

## Update Envoy

The proxy and the page of the traces use the same image of [Envoy](https://www.envoyproxy.io), with a fixed version in `docker/`. After an update, CI is the check: `test_proxy_in_docker.py` tries to get around the allowlist.
