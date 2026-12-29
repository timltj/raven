"""The cards: when Claude looks at a chat, what it answers, what the owner sees and changes, and Send.

- `replies.py`: from a message to a card. Start here. `at_agent.py` asks the agent for a draft, and `files.py` chooses the
  attachments that it gets.
- `due.py`: the rules for when a card is due, and if an answer still counts. Plain functions.
- `answer.py`: what Claude proposes, and if a card can show it. `reactions.py` has the emojis that it can suggest.
- `from_agent.py`: the cards of the conversation, and what it hears about all cards.
- `cards.py`: the one card of each chat. `card_text.py` and `new_messages.py` say how it looks.
- `send.py`: the only way to a person, after the owner's tap. `can_send.py` says if Telegram lets it now.
- `outcomes.py`: what became of a draft.
- `inbox.py`: who waits for the owner. `waiting.py` has the rule.
- `stickers.py`: what a card needs of the owner's stickers.
"""
