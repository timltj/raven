"""The bot's side of the agent, which runs Claude in a container of its own. All features of the bot use it.

- `client.py`: the calls to the agent.
- `work_requests.py`: the one way to ask it for something, with a restart, an agent that is away, and another try. It also gives
  the agent its memory at each start, and tells it what it can forget.
- `retry_policy.py`: what the end of some work says, and what follows from a failure.
- `scheduler.py`: which work is next, and what happens with its result. `health.py`: if Claude works now.
- `history.py`: what the agent can read of the chats. `attachments.py` brings it the attachments.
- `traces/`: the traces of all of it.
"""
