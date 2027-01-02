"""Fills Raven from the owner's export of their chats, once, before its first start. It isn't a part of the app.
The owner starts each step with `./raven import <step>`, which runs it in a container.

    ./raven import list    checks the export and writes the list of the people, and nothing else
    (the owner deletes the lines of everyone who stays out)
    ./raven import fill    stores the chats of the people on the list in the volume, with their attachments
    ./raven import two     Claude reads the two longest chats, and the step says what the others will take
    (the owner says go)
    ./raven import rest    Claude reads all others
    ./raven import look    shows the owner the memories that they pick, only in their Terminal
    ./raven import again   brings back all messages of some chats, and `rest` then reads them once more
    (the app starts)
    ./raven import finish  deletes the export and all that only the import needs

Beside it, `backup.py` is the program of `./raven backup` and `./raven restore`. It is here because this image has the
library for the encryption, and the one of the app doesn't.

Start to read at `steps.py`. Nothing but `look.py` may print a name, a message or a path: only counts, the time zone of the
settings, the age of the newest message, and the texts of `RefusedError`.
"""
