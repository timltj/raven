# Security

Raven reads private chats, so a way around one of its [safety rules](docs/architecture.md#safety-rules) is the most useful thing that you can report.

## Report a vulnerability

Please [report it privately](https://github.com/timltj/raven/security/advisories/new), and not in an issue. Say what you did and what happened. Use made-up chats and people, and leave out tokens and real messages.

This is a personal project, so there is no fixed time for an answer. Only the latest `main` gets fixes.

## What counts

- A message goes out without the owner's tap.
- The agent gets the Telegram token or the login of Claude, or reaches a site that isn't on the allowlist.
- A message, a file or a sticker of someone else changes what only the owner may change.
- Private text gets into the log.

The [known limitations](docs/architecture.md#known-limitations) are no news.
