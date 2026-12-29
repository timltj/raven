# Sessions stay in files

The owner wanted a conversation that survives a restart, maybe in Postgres. The Agent SDK does it with files: it writes each session to one, and resumes it by its id. It has no database of its own. With `session_store`, it can copy sessions to one, through an adapter that we would have to maintain. The file always comes first, and the database is its mirror.

That helps if several hosts share sessions, or if a container has no lasting disk. Raven runs on one host with a Docker volume. The memory has to be files anyway, because the SDK reads it like that. So [6](0006-plain-files-and-no-database.md) still holds.

**The price:** if Raven ever runs on several hosts, it needs the adapter then.
