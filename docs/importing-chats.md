# Importing chats

The import fills Raven once from an export of your own chats, before its first start. Claude reads the last 12 months of each chat, at most 2,000 messages, and writes the first memories. The bot then keeps the latest 200 messages of each chat, with their photos, videos and files.

It needs only the export and its password. But only **Telegram for Mac** makes an export in this form. The steps themselves run on any host, once the export is there. Do steps 1 to 3 of [Set up Raven](getting-started.md) first, and don't start the bot yet: after its first start, nothing more can come in.

## Steps

1. **Make the export.** In Telegram for Mac, open Settings > Data and Storage > Export Telegram Data.
   - Under Chats, choose **Personal chats**. The import uses nothing else.
   - Under Media, choose **Photos, Video Files, Video Messages, Stickers, GIFs and Files**. Voice messages stay out in any case, because nobody can listen to them.
   - Set the maximum file size to 20 MB or more. The bot opens nothing larger.
   - As the format, take **HTML**.
   - Leave **Encrypt Export** on. Telegram shows the password once, when the export starts, so copy it then.
   - Save it straight into a folder such as Downloads.

   Telegram may let you wait for some hours before it begins. The export holds all of your chats, so the last step here deletes it.

2. **Check it, and get the list of people.** The script asks for the folder and the password, and shows neither. Nothing is stored yet, and nothing goes to Claude.

   ```sh
   ./raven import list
   ```

   It also says how much space the attachments take, in which time zone it read the export, and how old the newest message is. The export doesn't say its time zone, so check that age: if it is some hours off, the script says what to do.

3. **Take people out.** Open `import-list/raven-import/people.txt`. Delete the line of each person who shall stay out, and the line that says that you haven't checked it. The list has only people with whom both sides wrote, and whose last message is at most 12 months old. It can't tell a business from a friend.

4. **Store the chats.** Phone numbers, email addresses and surnames are removed first, also inside a link. Then you hear how many attachments came in, and how many Telegram had left out.

   ```sh
   ./raven import fill
   ```

5. **Let Claude read two chats.** Then you hear how many are left, and what they take at most. In a test, 2,000 short messages took 20 seconds and $0.51 at list price. Claude reads only the words here, and looks at no attachment. This goes from your host straight to Anthropic, and not through the proxy, which doesn't run yet. Claude has no tools here.

   ```sh
   ./raven import two
   ```

6. **Let it read the rest.** You can stop with Ctrl-C and do the same step again. At the limit of your plan it waits, and goes on by itself.

   ```sh
   ./raven import rest
   ```

7. **Read some memories.** This is the only step that shows names and words, and it works only in a terminal.

   ```sh
   ./raven import look
   ```

   If something is wrong in all of them, correct the instructions for Claude. Then `./raven import again` asks which chats Claude shall read once more, and `./raven import rest` does it.

8. **Start the bot**, and go on with [step 5 of the setup](getting-started.md#steps): pair your account, and connect the bot. Do it soon, because what is written between the export and the connection is missing. A chat whose last message is older than 24 hours gets no card until the person writes again.

   ```sh
   ./raven start
   ```

9. **Delete the export**, and all that only the import needed. The script asks for your yes. The bot can run meanwhile.

   ```sh
   ./raven import finish
   ```

You can stop at any moment and do the same step again. All steps but `look` print only counts, the time zone and the age of the newest message. Nothing decrypted touches your disk outside of the bot's own volume, except the list of names, which goes in the last step. The folder name of an export can hold its password, so the script puts neither into a command or a log.

## The attachments

Telegram gives a bot nothing from before it was connected. So the attachments from the export stay on your disk, in the bot's volume. One that comes later stays in Telegram, and the bot gets it when it needs it.

- **They take the space that `list` names, at most.** Only the latest 200 messages of a chat bring theirs, and each one is at most 20 MB. `RAVEN_MESSAGES_KEPT` changes the 200.
- **They go with their message**: when it is edited or deleted, when 200 newer ones have come, or when you delete the chat.
- **The import opens none.** The agent opens one when Claude needs it, in the same way as any other.
- **What Telegram left out** is a file above your limit, a kind that you didn't choose, or one that it couldn't load. The bot knows that it was there, and sees its preview if the export has one.

## Limits

- **A person without a profile photo can't come in.** Only the name of the photo's file says which account someone has. The script says how many there are. The bot starts with them when their next message comes.
- **The numbers of the messages can't be checked against Telegram.** The bot finds an edited or deleted message by its number. In a real export of December 2026, they were the same as the bot's. The script refuses an export in which they can't be, but it can't prove that they are.
- **What changes between the export and the connection is missing**: new messages, edits and deletions.
- **The first name is only a guess** until the person writes. The export has only the full name, so its first word counts as the first name, and the rest as surnames.
- **A message can be an hour early**, if it is from the hour that comes twice when summer time ends.
- **`./raven backup` takes the attachments along, and needs a lot of memory for them**: about seven times their size. It may use up to 3 GB, which is enough for about 400 MB. With more, the script says that the memory wasn't enough, no file is left, and the bot goes on. Then give the service `backup` a higher `mem_limit` in `docker/compose.yaml`, and give Docker that much too. A restore needs the same.
- **If the Mac's time zone changed**, all times are off by the same hours. Nothing in the export shows it, so check the age in step 2.
