"""The stickers that a draft can have: the owner's packs, and the ones that they use in a chat.

Start with `stickers.py`, which has the packs and finds the sticker that Claude chose. What the cards need of it is the
protocol `StickersOfOwner` on their side, and `app.py` gives it.

- `descriptions.py`: Claude looks once at each sticker of a pack, and says what is on it.
- `news.py`: the one message about packs that are new.
- `page.py`: `/stickers`, to see the packs and remove one.
"""
