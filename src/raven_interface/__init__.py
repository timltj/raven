"""What the bot (`raven`) and the agent (`raven_agent`) say to each other over HTTP. Both import it, and it imports neither.

Only the bot calls. The agent has a shell and reads what strangers wrote, so it has no address of the bot, and everything
that it wants from there comes as an event of a stream.

    work.py     what the bot asks for, and the paths
    events.py   what the agent gives back, one JSON object on each line
    attachments.py    how an attachment gets to the agent
    sources.py  which messages a line of the memory comes from
    trace.py    what the bot needs for the trace of it
    settings.py what the agent gets of `.env`
    tools.py    the names of the tools that both must know
"""
