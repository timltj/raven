# Decisions

Why Raven is built as it is. Each page has one decision that was a real choice, and what it costs. [The architecture](../architecture.md) has the rules that follow from them.

1. [Only a tap sends](0001-only-a-tap-sends.md)
2. [A connected bot, and no login as the owner](0002-a-connected-bot-and-no-login.md)
3. [Claude decides, and code only guards](0003-claude-decides-and-code-guards.md)
4. [One session and one memory for each chat](0004-one-session-and-memory-for-each-chat.md), replaced by 20
5. [A Linux sandbox around each run of Claude](0005-a-linux-sandbox-around-claude.md), replaced by 21
6. [Plain files, and no database](0006-plain-files-and-no-database.md)
7. [The Assistant reads all chats, and writes to nobody](0007-the-assistant-reads-all-and-writes-to-nobody.md), replaced by 20
8. [A URL allowlist for each session](0008-a-url-allowlist-for-each-session.md), replaced by 22
9. [Nothing runs code](0009-nothing-runs-code.md), replaced by 21
10. [A new memory waits for a red button](0010-a-new-memory-waits-for-a-red-button.md), replaced by 20
11. [Videos, zip and Office files open in the second container](0011-strangers-files-open-in-the-second-container.md), replaced by 21
12. [Drafts see the attachments of their chat](0012-drafts-see-attachments.md)
13. [Claude looks at each sticker once](0013-claude-looks-at-each-sticker-once.md)
14. [The import needs only the export](0014-the-import-needs-only-the-export.md)
15. [Claude runs through the Agent SDK](0015-claude-runs-through-the-agent-sdk.md)
16. [The tools of the Assistant run in the app](0016-the-tools-of-the-assistant-run-in-the-app.md), replaced by 21
17. [Traces in an MLflow beside Raven](0017-traces-in-an-mlflow-beside-raven.md)
18. [Telegram tidies the bot chat](0018-telegram-tidies-the-bot-chat.md)
19. [What is deleted goes from the traces too](0019-what-is-deleted-goes-from-the-traces-too.md)
20. [One conversation and one memory](0020-one-conversation-and-one-memory.md)
21. [The agent has a container of its own](0021-the-agent-has-a-container-of-its-own.md)
22. [A standard proxy is the only way out](0022-a-standard-proxy-is-the-only-way-out.md)
23. [A person's message gets a side session](0023-a-persons-message-gets-a-side-session.md)
24. [Sessions stay in files](0024-sessions-stay-in-files.md)
25. [The bot is ordered by feature](0025-the-bot-is-ordered-by-feature.md)
26. [`/clear` empties the bot chat too](0026-clear-empties-the-bot-chat-too.md)
27. [One model for all](0027-one-model-for-all.md)
28. [A serious message gets a draft too](0028-a-serious-message-gets-a-draft-too.md)
