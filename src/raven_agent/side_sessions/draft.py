"""A card that comes by itself: somebody wrote, and a side session prepares the owner's reply.

What that person wrote is in its prompt, so it can be an attack. That is why the session gets nothing about anyone else, and
why its tools can do only two things: show a card for this chat, and search the stickers that the card can have. Our code says
which chat it is, and Claude can't.
"""

import json
from collections.abc import Callable, Iterator
from datetime import datetime
from functools import partial
from pathlib import Path
from typing import Any

from claude_agent_sdk import SdkMcpTool, tool

from raven_agent.jobs import Job
from raven_agent.preferences import Preferences
from raven_agent.prompt import CARDS, as_data, text_of
from raven_agent.side_sessions.session import CacheBreakpoint, File, SideSessions
from raven_agent.side_sessions.stickers import find_stickers, of_chat
from raven_agent.skills import DRAFTING, STICKERS, as_text
from raven_agent.storage.attachments import Attachments
from raven_agent.storage.disk import read_chat
from raven_agent.storage.memory import MemoryFolder, without_notes
from raven_agent.tools import ABOUT_CARD, NOBODY
from raven_interface.events import Card, CardContent, End, FileNotSeen, Reason
from raven_interface.settings import AgentSettings
from raven_interface.work import FACTS, VOICE, Answer, CardFor

Json = dict[str, Any]
MOST_BYTES = 18 << 20  # Of all attachments together. One request to Claude takes 32 MB, and they get longer on the way.
MOST_TEXT = 100_000  # Characters of all texts in them.
NOT_LOOKED = "It can't be opened."
TOO_MUCH = "Not all of it is here, because it is too much."
WHEN = "%a %d %b %Y, %H:%M"

RULES = text_of("side/draft.md")


class Cards:
    """The handler for `CardFor`."""

    def __init__(
        self,
        side_sessions: SideSessions,
        settings: AgentSettings,
        chosen: Preferences,
        chats: Path,
        memory: MemoryFolder,
        attachments: Attachments,
        now: Callable[[], datetime],
    ) -> None:
        self._side_sessions = side_sessions
        self._settings = settings
        self._chosen = chosen
        self._chats = chats
        self._memory = memory
        self._attachments = attachments
        self._now = now

    async def __call__(self, job: Job) -> End:
        work = job.work
        assert isinstance(work, CardFor)
        *messages, last = read_chat(self._chats, work.chat)
        said: list[Answer | None] = []  # To each card.
        tools = [_card(job, work.chat, last["version"], said)]
        if stickers := of_chat(self._chats, work.chat):
            tools.append(find_stickers(stickers, *self._skills(STICKERS)))
        run = partial(
            self._side_sessions.run,
            self._instructions(),
            tools=tools,
            is_over=lambda: any(each is None or each.is_done for each in said),
        )
        about, files, not_seen = self._files(work)
        chat, data = _as_lines(messages), self._data(work)
        for each in not_seen:
            job.tell(each)
        first = await run([*chat, as_data(data | about, indent=1), *files])
        if not files or said or first.end.why not in (Reason.FAILED, Reason.DECLINED, Reason.PROXY_REFUSED):
            return first.end
        # The attachments can be the reason, and a person must not be able to keep a card away with one.
        for number in {*work.files} - {each.message for each in not_seen}:
            job.tell(FileNotSeen(chat=work.chat, message=number, why="failed"))
        without = {"attachments": [{"number": each, "problem": NOT_LOOKED} for each in work.files]}
        second = await run([*chat, as_data(data | without, indent=1)])
        return second.end.model_copy(update={"cost": first.end.cost + second.end.cost})

    def _instructions(self) -> str:
        """Nothing from a chat may ever be in it. The voice and the facts are the owner's own."""
        rules = RULES.format(name=self._settings.name, pronouns=self._settings.pronouns, cards=CARDS)
        voice, facts = (without_notes(self._memory.text(each))[0].strip() for each in (VOICE, FACTS))
        return "\n\n".join(
            [rules, *self._skills(DRAFTING), f"# How the owner writes\n\n{voice}", f"# About the owner\n\n{facts}"]
        )

    def _skills(self, *names: str) -> list[str]:
        """The texts of those that are on."""
        return [as_text(each) for each in names if each not in self._chosen.now.skills_off]

    def _data(self, work: CardFor) -> Json:
        """All that can be another one in the next draft of this chat."""
        its = {
            "now": f"{self._now():{WHEN}}",
            "person": work.name,
            "memory": self._memory.of(work.chat),
            "maybe_sent": work.maybe_sent,
        }
        return {name: value for name, value in its.items() if value}

    def _files(self, work: CardFor) -> tuple[Json, list[str | File], list[FileNotSeen]]:
        """What the data says about the attachments, the attachments themselves, and those of which nothing is there."""
        about, blocks, not_seen = list[Json](), list[str | File](), list[FileNotSeen]()
        bytes_left, text_left = MOST_BYTES, MOST_TEXT
        for number in sorted(work.files, reverse=True):  # The newest one matters most.
            found = self._attachments.find(work.chat, number)
            if found is None or found.why:
                why = found.why if found else "no_answer"
                not_seen.append(FileNotSeen(chat=work.chat, message=number, why=why))
                about.append(found.about if found else {"number": number, "problem": NOT_LOOKED})
                continue
            its = json.loads(json.dumps(found.about))  # A copy, because the paths in it change.
            is_cut = False
            for part in _parts(its):
                path = Path(part["path"])
                content, part["path"] = path.read_bytes(), f"{number}/{path.name}"
                if path.suffix == ".txt":
                    text = content.decode(errors="replace")
                    is_cut |= len(text) > text_left
                    content = text[:text_left].encode()
                    text_left -= min(len(text), text_left)
                if not content or len(content) > bytes_left:
                    is_cut = True
                    continue
                bytes_left -= len(content)
                blocks += [f"{part['path']}:", File(path.name, content)]
            about.append(its | ({"note": f"{its.get('note', '')} {TOO_MUCH}".strip()} if is_cut else {}))
        return {"attachments": about} if about else {}, blocks, not_seen


def _as_lines(messages: list[Json]) -> list[str]:
    """Each one is a text of its own, because the service finds what it has kept only by whole ones. It looks at the last 20, so
    more new messages than that within an hour cost the whole chat once more."""
    lines = [f"{as_data(each)}\n" for each in messages]
    return [*lines[:-1], *map(CacheBreakpoint, lines[-1:])]


def _parts(about: Json) -> Iterator[Json]:
    """Whatever has a path in it: one file, a moment of a video, or something in a zip."""
    for each in (about, *about.get("inside", [])):
        yield from (part for part in (each, *each.get("paths", [])) if "path" in part)


def _card(job: Job, chat: int, version: str, said: list[Answer | None]) -> SdkMcpTool[Any]:
    @tool("card", ABOUT_CARD, CardContent.model_json_schema())
    async def card(given: Json) -> Json:
        fields = CardContent.model_validate(given).model_dump()
        answer = await job.ask(lambda number: Card(id=number, chat=chat, version=version, **fields))
        said.append(answer)
        return {"content": [{"type": "text", "text": answer.said if answer else NOBODY}]}

    return card
