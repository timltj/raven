"""What the agent can read of the chats: `data/history/`, with a file for each chat, an index, and a list of the owner's stickers. The bot writes it, and
the agent has only this folder of the bot's data, and only to read (`docker/compose.yaml`).

It is a copy, so that nothing gets there that isn't for Claude: no username, no mark of a surname, no link with a private
detail in it, and no number of a file at Telegram.
"""

import json
from collections.abc import Callable
from pathlib import Path
from typing import Any

from raven.chats.attachments import file_of, for_claude
from raven.chats.prompt_format import message_for_claude
from raven.chats.state import Message
from raven.chats.store import ChatStore, names_of
from raven.core.clock import written
from raven.core.storage import write_whole

FOLDER = "history"
INDEX = "index.json"
STICKERS = "stickers.jsonl"


class History:
    def __init__(self, data: Path, chats: ChatStore, stickers: Callable[[], str] = lambda: "") -> None:
        """`stickers`: a line for each one that the owner has, or nothing."""
        self._stickers = stickers
        self._folder = data / FOLDER
        self._chats = chats
        # From a stop in the middle. Its chat can be gone, so nobody would write it.
        for half in self._folder.glob(".*.new"):
            half.unlink()
        self._written: dict[
            int, str
        ] = {}  # The version of each chat that is there. Empty at a start, so all is written.
        self._index = ""
        self._listed: str | None = None  # What `STICKERS` has now.

    def write(self) -> None:
        """Bring it up to date. What was edited or deleted in a chat is gone here in the same step of the loop."""
        chats = self._chats.all()
        for chat in chats:
            if (version := self._chats.version(chat)) != self._written.get(chat):
                lines = [json.dumps(self._describe(each), ensure_ascii=False) for each in self._chats.messages(chat)]
                # With the version in the same file, a card can say which messages Claude had read.
                lines.append(json.dumps({"version": version}))
                write_whole(self._folder / f"{chat}.jsonl", "".join(f"{line}\n" for line in lines))
                self._written[chat] = version
        there = {STICKERS, *(f"{chat}.jsonl" for chat in chats)}
        for path in self._folder.glob("*.jsonl") if len(self._written) != len(chats) or not self._index else ():
            if path.name not in there:
                path.unlink()
        self._written = {chat: version for chat, version in self._written.items() if chat in chats}
        if (index := self._describe_all(chats)) != self._index:
            write_whole(self._folder / INDEX, index)
            self._index = index
        if (listed := self._stickers()) != self._listed:
            if listed:
                write_whole(self._folder / STICKERS, listed)
            else:
                (self._folder / STICKERS).unlink(missing_ok=True)
            self._listed = listed

    def _describe(self, message: Message) -> dict[str, Any]:
        file = file_of(message, self._chats.first_start_at)
        return {**message_for_claude(message), **({"file": for_claude(file)} if file else {})}

    def _describe_all(self, chats: list[int]) -> str:
        names = names_of({chat: self._chats.state(chat) for chat in chats}, for_claude=True)
        found = []
        for chat in chats:
            messages = self._chats.messages(chat)
            newest = {"newest_message": written(messages[-1].at)} if messages else {}
            found.append({"chat": chat, "first_name": names[chat], "file": f"{chat}.jsonl", **newest})
        return json.dumps(found, ensure_ascii=False, indent=1) + "\n"
