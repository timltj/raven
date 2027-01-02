<p>
<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/art/banner-dark.svg">
  <img src="docs/art/banner-light.svg" width="100%" alt="Raven. Claude drafts your Telegram replies, and nothing goes out without your tap. A raven holds a sealed letter in its bill. Beside it is a card with a new message from Alex, a draft for Alex, and the buttons Send, Copy to chat, Say what to change, and Dismiss.">
</picture>
</p>

**A human-in-the-loop assistant for Telegram, built on the Claude Agent SDK.**

[![ci](https://github.com/timltj/raven/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/timltj/raven/actions/workflows/ci.yml)
[![Python 3.15](https://img.shields.io/badge/python-3.15-blue)](pyproject.toml)
[![MIT](https://img.shields.io/badge/license-MIT-green)](LICENSE)

## How it works

<p>
<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/art/business-dark.svg">
  <img src="docs/art/business-light.svg" width="100%" alt="What happens to a message. Alex writes that the slides are ready: Claude writes a draft in your style, and you tap Send or say what to change. Sam asks to meet at 3: Claude asks you first, and the draft comes after your answer. Jordan needs sick leave: Claude writes a draft and marks it as serious, and you review it. Ben says ok thanks: no reply is needed. After your tap on Send, the bot sends exactly what is on the card, only once.">
</picture>
</p>

<p>
<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/art/chat-dark.svg">
  <img src="docs/art/chat-light.svg" width="100%" alt="Your chat with the bot, with made-up people. A card shows a new message from Alex and a draft, with the buttons Send, Copy to chat, Say what to change, and Dismiss. You reply: shorter, more casual, and a new draft comes. You ask what Alex said about the budget, and get the answer. You type: tell Ben I'm 10 min late, and get a draft for Ben. You say what Mira's cat is called, and the bot saves it.">
</picture>
</p>

Raven also searches the web, reads the files that people send, and finds stickers in your packs.

## Quick start

You need a Telegram bot, a Claude API key and a host with Docker 28 or newer. The [setup guide](docs/getting-started.md) has each step.

```sh
cp .env.sample .env && chmod 600 .env    # your tokens and settings
mkdir -p me && cp -n examples/*.md me/    # how you write, and facts about you: edit them
./raven start
```

## Architecture

<p>
<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/art/architecture-dark.svg">
  <img src="docs/art/architecture-light.svg" width="100%" alt="Architecture. Five Docker containers run on your host. The container raven is the bot: it has the Telegram token, stores the chats, shows the cards, and sends after your tap. It reaches the Telegram Bot API with long polling. raven-agent runs Claude through the Claude Agent SDK: one lasting conversation with all tools, and short side sessions that can only show a card and search the owner's stickers. It has no token and no internet, and talks only to the bot and to the proxy. raven-proxy is Envoy: it adds the Claude login, and lets through only messages to Claude and the sites on your allowlist. raven-mlflow keeps a trace of each run for 30 days, without internet. raven-trace-page is a second Envoy, which passes the page of MLflow on to your browser, only on this host. The volumes are raven-data, raven-agent and raven-traces. Of .env, each container gets only what it needs, and only the proxy gets the login.">
</picture>
</p>

See [the flows](docs/user-guide.md#what-happens-inside) and [the decisions](docs/adrs/README.md).

## Security

Any message can hold a prompt injection. So Claude only proposes, and the code around it sets the limits. Each one links to its test:

| Limit | How |
|---|---|
| [Only your tap sends](tests/raven/telegram/test_gateway.py) | One gateway for every call to Telegram |
| [Nothing goes out twice](tests/raven/cards/test_send_once.py) | Each send is noted on the disk first |
| [Claude holds no token](tests/raven/container/test_agent_in_docker.py) | Its container has none, and the proxy adds the login |
| [Claude reaches only allowed sites](tests/raven/container/test_proxy_in_docker.py) | The proxy is its only way out |
| [A stranger's message can only lead to a card](tests/raven_agent/side_sessions/test_session.py) | Its session has no other tool |

[What this doesn't stop](docs/architecture.md#known-limitations)

## Documentation

- [Guide](docs/user-guide.md): what you can type, and the limits
- [Import](docs/importing-chats.md): start with your old chats
- [Logging](docs/logging.md): every log code, and what to do
- [Development](CONTRIBUTING.md): run the tests, and find your way in the code
- [Design](docs/architecture.md): every safety rule

## License

[MIT](LICENSE) © [Timothy Lim](https://github.com/timltj). Built with Claude. Not affiliated with Telegram, Anthropic or Docker.
