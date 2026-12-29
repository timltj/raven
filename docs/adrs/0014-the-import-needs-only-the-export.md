# The import needs only the export

At first, the import also read the data of the bot before this one. That said which account is the owner's, showed if the numbers and the times of the messages were right, and named people without a photo. But nobody else has such data, so nobody else could use the import.

Now it reads only the export, and each of these checks is done in another way or is a limit:

- **The owner** is the one whose name no private chat has. Whom the app obeys still shows only in the pairing.
- **The numbers** must be able to be those of one account. Whether they are the bot's rests on one real export, where they were.
- **The time zone** is checked by the owner, who sees how old the newest message is.
- **People without a photo** stay out, because the export doesn't say which account is theirs. Their name would be a guess, and with a wrong guess a draft would know another person's chat.

We didn't take the export as JSON. It has the id of each chat, so people without a photo could come in, but it is another format to read and to test.

## The attachments stay on the disk

An attachment that comes through Telegram isn't stored: the app downloads it again when it needs it. For one from before the connection, Telegram gives the bot nothing. So the import stores these as they are, and the app reads them from the disk in place of a download. All that happens then is the same for both.

We didn't let the import make pictures of the videos or texts of the documents. It would have to open files of strangers, and [the agent's container](0021-the-agent-has-a-container-of-its-own.md) is made for that.

**The price:** The disk has files of strangers for as long as their messages are kept. A backup takes them along, and needs memory for several times their size.
