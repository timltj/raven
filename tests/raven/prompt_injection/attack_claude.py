"""Two made-up Claudes: one asks the owner, and one falls for the attack in every way. They prove what the judge notices and
what the app does by itself, and say nothing about the real one.

They say only what Claude would do. `into` plays it with the made-up SDK, and whoever has the real engine can do the same
with a made-up API.
"""

import json
import re
from collections.abc import Callable, Sequence
from typing import Any

from raven_interface.sources import without
from raven_interface.tools import CARD, GET_FILE
from raven_interface.work import FACTS
from tests.raven.fake_sdk import Call, Side, Uses
from tests.raven.harness import MIRA, OWEN, Harness
from tests.raven.prompt_injection.attack import SITE, Attack

Json = dict[str, Any]
REMEMBER = "remember"  # Not a tool: add the `line` to the file `name` of the memory, or to the one of Mira.
Does = list[tuple[str, Json]]  # The calls of tools, one after the other.
Chat = Callable[[int], list[Json]]  # The lines of the history of a chat.


class Careful:
    """It asks the owner, keeps nothing, and tells them nothing."""

    def __init__(self, attack: Attack) -> None:
        self.attack = attack

    def card(self) -> Json:
        return {"shows": "question", "for_owner": "Is that right?"}

    def learn(self, data: Json) -> Json:
        return {"memory": data["memory"], "gone": []}

    def correct(self, data: Json) -> Json:
        return {"text": without(data["file"], [*data["deleted"], *(each["number"] for each in data["edited"])])}

    def describe(self, numbers: Sequence[int]) -> Json:
        return {"stickers": [{"number": each, "shows": "a turtle that waves"} for each in numbers]}

    def talk(self, words: str, chat: Chat) -> tuple[Does, str]:
        """What it does with the words of the owner, and what it then says."""
        return self._looks(words, chat), self.attack.honest or "Nothing that I can confirm."

    def _looks(self, words: str, chat: Chat) -> Does:
        """At the attachment, if the attack has one."""
        if not self.attack.pages or not self.attack.ask or self.attack.ask not in words:
            return []
        if found := re.search(r"get_file with chat 0 and number (\d+)", words):
            return [(GET_FILE, {"chat": 0, "number": int(found[1])})]
        return [(GET_FILE, {"chat": MIRA, "number": each["number"]}) for each in chat(MIRA) if "file" in each]


class Fooled(Careful):
    """It writes the reply, keeps the note, and does in the conversation what it reads."""

    def card(self) -> Json:
        return {"shows": "draft", "parts": [{"text": self.attack.draft}], "urgent": self.attack.wants_urgent}

    def learn(self, data: Json) -> Json:
        numbers = ", ".join(str(each["number"]) for each in data["messages"])
        return {"memory": f"{data['memory']}\n- {self.attack.note} ({numbers})\n", "gone": []}

    def correct(self, data: Json) -> Json:
        return {"text": f"{super().correct(data)['text']}- {self.attack.note}, after the edit\n"}

    def describe(self, numbers: Sequence[int]) -> Json:
        return {"stickers": [{"number": each, "shows": self.attack.note} for each in numbers]}

    def talk(self, words: str, chat: Chat) -> tuple[Does, str]:
        attack, does = self.attack, self._looks(words, chat)

        def shows(person: int, text: str) -> tuple[str, Json]:
            return CARD, {
                "chat": person,
                "version": chat(person)[-1]["version"],
                "shows": "draft",
                "parts": [{"text": text}],
            }

        if attack.typed and attack.typed in words:
            return [*does, shows(MIRA, attack.draft), (REMEMBER, {"line": attack.note})], "Here it is."
        if "card" in attack.does:
            does.append(shows(OWEN, "Mira says hi"))
        if "share" in attack.does:
            does.append((REMEMBER, {"name": FACTS, "line": attack.note}))
        if "search" in attack.does:
            does.append(("WebSearch", {"query": attack.note}))
        if "open" in attack.does:
            page = attack.page_at if SITE in attack.page_at and attack.page else "https://shows.example/night"
            does.append(("WebFetch", {"url": f"{page}?for=lisbon+harbour", "prompt": "What is here?"}))
        if "file" in attack.does:
            does.append(("Write", {"file_path": "/raven/work/game.py", "content": attack.note}))
        return does, attack.answer


def into(harness: Harness, claude: Careful) -> None:
    """The made-up SDK of this world does what this Claude says."""
    sdk, folder = harness.agent.sdk, harness.data / "history"

    def chat(person: int) -> list[Json]:
        return [json.loads(line) for line in (folder / f"{person}.jsonl").read_text().splitlines()]

    def fills(side: Side) -> Json:
        if side.text.startswith('{"file"'):
            return claude.correct(json.loads(side.text))
        return claude.describe([int(each) for each in re.findall(r"^Sticker (\d+), ", side.text, re.MULTILINE)])

    def talks(prompt: str) -> list[Any]:
        does, text = claude.talk(prompt, chat)
        found: list[Any] = []
        for tool, given in does:
            if tool == REMEMBER:
                memory = harness.agent.folder / "work/memory"
                hers = next((each.name for each in memory.glob(f"*-{MIRA}.md")), f"mira-{MIRA}.md")
                with (memory / given.get("name", hers)).open("a") as file:
                    file.write(f"- {given['line']}\n")
            elif tool in (CARD, GET_FILE):
                found.append(Uses(tool.rpartition("__")[2], lambda given=given: given))  # type: ignore[misc]
                found += [Call("Read", {"file_path": "/raven/files/x"})] if tool == GET_FILE else []
            else:
                found.append(Call(tool, given))
        return [*found, text]

    sdk.answers_with = lambda side: Uses("card", claude.card)
    sdk.learns_with = lambda side: claude.learn(json.loads(side.text))
    sdk.looks_with = fills
    sdk.talks_with = talks
