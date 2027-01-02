# Logging

Each thing that Raven does is one line, with a code that never changes its meaning:

```
2026-12-27 14:00:05  INFO     [AUTH-001]    account_paired
```

A line holds no name, message, draft, memory or token, so you can paste the log anywhere. Only before you have paired, it also shows the pairing code, which you must keep to yourself. A chat is a short code, and **Details** below `/status` in your bot chat says who it is. All lines of one run of Claude have the same `run=`. The agent and the proxy have a few lines too, without such a code: the agent the type and the place of an error, and the proxy the sites of your allowlist and if a request passed. `./raven logs` shows all three. Docker keeps the latest 50 MB.


<!-- log codes: made from core/events.py -->
| Code | Name | Severity | What it means, and what to do |
|---|---|---|---|
| `APP-001` | `app_started` | INFO | The bot runs. |
| `APP-002` | `app_stopped` | INFO | Someone stopped the bot. |
| `APP-003` | `app_crashed` | CRITICAL | A bug stopped the bot. Docker starts it again. |
| `APP-004` | `work_failed` | ERROR | A bug ended one piece of work. The bot goes on without it. |
| `AUTH-001` | `account_paired` | INFO | The bot obeys this account from now on, and no other. |
| `AUTH-002` | `pairing_waits` | INFO | Nobody has paired yet. Send the code to the bot. |
| `AUTH-003` | `wrong_code` | WARNING | Someone wrote to the bot without the right code. |
| `AUTH-004` | `stranger_ignored` | WARNING | Another account wrote to the bot or tapped. |
| `CONN-001` | `connected` | INFO | The owner's chats come in. The fields are the rights that they gave. |
| `CONN-002` | `disconnected` | WARNING | No chat comes in. Connect the bot again in Telegram's settings. |
| `CONN-003` | `foreign_connection` | WARNING | Another account connected the bot. Nothing of it is stored. |
| `TG-001` | `telegram_fails` | WARNING | Telegram gives no answer. The bot tries again by itself. |
| `TG-002` | `telegram_works` | INFO | Telegram answers again. The field says how many seconds of it the host slept, such as with its lid closed. |
| `TG-003` | `write_refused` | ERROR | The gateway stopped a call that could write to a person. This is a bug. |
| `TG-004` | `update_unreadable` | ERROR | The bot can't read an update and skips it. Look at the real chat. |
| `TG-005` | `bot_token_refused` | CRITICAL | Telegram doesn't accept the token of the bot. Put a new one in .env. |
| `TG-006` | `message_refused` | ERROR | Telegram will never accept a message for the owner, such as the digest. |
| `TG-007` | `file_opened` | INFO | Claude got a photo or a file from Telegram. Size is in kilobytes. |
| `TG-008` | `file_not_opened` | WARNING | Claude can't look at a file. The field says why. |
| `TG-009` | `menu_not_set` | WARNING | Telegram didn't take the list of commands. Typing them works. |
| `TG-010` | `description_not_set` | WARNING | Telegram didn't take the text for an empty chat with the bot. Everything else works. |
| `MSG-001` | `message_stored` | DEBUG | A new message is in the folder of its chat. |
| `MSG-002` | `message_edited` | DEBUG | The stored message has the new words. |
| `MSG-003` | `messages_deleted` | DEBUG | Deleted messages are gone here too. |
| `MSG-004` | `message_skipped` | DEBUG | A message that the bot never stores. |
| `MSG-005` | `message_repeated` | DEBUG | Telegram gave a message twice. Nothing changed. |
| `CHAT-001` | `chat_started` | INFO | The first message of a chat: it has a folder now. |
| `CHAT-002` | `chat_deleted` | INFO | The folder of the chat is gone, with all that was in it. |
| `JOB-001` | `reply_due` | DEBUG | Claude looks at the chat in so many seconds, if nothing comes. |
| `JOB-002` | `run_waits` | WARNING | The run failed. It comes again in so many seconds. |
| `RUN-001` | `run_started` | INFO | Claude works on this chat. |
| `RUN-002` | `run_finished` | INFO | Claude answered. Cost is in dollars (list price). |
| `RUN-003` | `run_failed` | ERROR | Claude gave no answer that can be used. The field says why. |
| `RUN-004` | `result_dropped` | INFO | The chat changed during the run, so its answer is old. |
| `RUN-005` | `claude_unavailable` | WARNING | The limit, an outage, the token or key, or the model. The message in the bot chat says what to do. |
| `RUN-006` | `no_reply_needed` | INFO | Claude says that the chat needs no reply. |
| `MEM-005` | `memory_corrected` | INFO | A message was edited or deleted, and so many files of the memory changed. |
| `CARD-001` | `card_shown` | INFO | The owner has a new card for this chat. |
| `CARD-002` | `card_removed` | INFO | The card is gone, because nothing waits any more. |
| `CARD-003` | `card_refused` | ERROR | Telegram will never accept this card, so the owner doesn't see it. |
| `CARD-004` | `button_tapped` | DEBUG | The owner tapped a button. |
| `SEND-001` | `part_sent` | INFO | Telegram took this message of the draft that the owner tapped. |
| `SEND-002` | `draft_sent` | INFO | All messages of the draft are out. |
| `SEND-003` | `send_refused` | INFO | The bot sent nothing after a tap. The field says why. |
| `SEND-004` | `send_rejected` | WARNING | Telegram didn't take this message of the draft, or was not reached. |
| `SEND-005` | `send_unclear` | ERROR | This message may have arrived or not. Look at the chat. It never goes out again. |
| `SEND-006` | `chat_read` | DEBUG | The chat is marked as read after a send. |
| `SEND-007` | `read_failed` | WARNING | The draft is out, but the chat is not marked as read. |
| `SEND-008` | `send_changed` | DEBUG | The card has a Send button now, or has lost it. |
| `SEND-009` | `sticker_refused` | WARNING | The owner can't see this sticker, so the draft is without it. |
| `SEND-010` | `pack_added` | INFO | The owner gave the bot a pack with so many stickers. |
| `SEND-011` | `pack_refused` | WARNING | Telegram didn't give a pack, or no sticker in it can be used. |
| `SEND-012` | `stickers_seen` | INFO | Claude looked at so many stickers of the owner's packs, and described so many. |
| `SEND-013` | `pack_removed` | INFO | The owner removed a pack with so many stickers. |
| `AGENT-001` | `agent_asked` | INFO | What the owner typed waits for the agent. The field says if it was /clear. |
| `AGENT-002` | `agent_answered` | INFO | The agent answered. Cost is in dollars (list price). |
| `AGENT-003` | `agent_away` | WARNING | The agent gives no answer, and the owner knows. It comes back by itself, or `docker logs raven-agent` says why not. |
| `AGENT-004` | `agent_back` | INFO | The agent answers again. |
| `AGENT-005` | `agent_got_memory` | INFO | The agent had no memory yet, and has now all that the bot knew until today. |
| `AGENT-006` | `agent_question` | INFO | Claude asks the owner something, and waits for the answer. |
| `AGENT-007` | `agent_learned` | INFO | Claude read the new messages of a chat for its memory, once a day. The field says if the memory changed. |
| `AGENT-008` | `agent_kept_memory` | WARNING | The bot has a memory from before, and the agent has another one, which stays. The older files stay too, unused. |
| `FILE-001` | `write_failed` | ERROR | The bot can't write to the disk. Is it full? Nothing is lost, it tries again. |
| `FILE-002` | `file_damaged` | ERROR | A file can't be read. It is set aside, and a new one starts. |
| `FILE-003` | `voice_copied` | INFO | The voice and the facts are copied from me/, once. |
| `TRACE-001` | `traces_deleted` | INFO | Every trace that could have something deleted or forgotten is gone too. |
| `TRACE-002` | `mlflow_fails` | WARNING | MLflow gives no answer, so new traces get lost. What must go from the old ones goes as soon as it works again. |
| `TRACE-003` | `mlflow_works` | INFO | MLflow answers again. |
| `ALERT-001` | `link_broken` | WARNING | Claude wrote a link that is in no message. It can't be opened now. |
| `ALERT-002` | `trouble_told` | INFO | The owner has the one message that Claude can't work now, and why. |
| `ALERT-003` | `trouble_over` | INFO | Claude works again, so that message is gone. |
| `ALERT-004` | `digest_told` | INFO | The digest of the day, or one that was missed. If it is empty, the owner gets none. |
<!-- end of the log codes -->
