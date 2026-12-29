"""The attachments that the bot gave. Each one is opened as soon as it is here, so Claude can see it at once.

What came out of it is in `files/<chat>/<message>/`, and `about.json` there says what is what. The bot decides what goes there
and what must go. If something is missing, Claude's tool asks the bot for it.
"""

import asyncio
import json
import os
import re
import shutil
import signal
import sys
from contextlib import suppress
from pathlib import Path
from typing import Any

from raven_agent.jobs import Job
from raven_agent.storage import opener
from raven_agent.storage.disk import write_whole
from raven_interface.attachments import CHOSEN, FileGiven, FileOpened
from raven_interface.events import FileNotSeen, FileWanted
from raven_interface.work import Sent

Json = dict[str, Any]
SECONDS = 12  # For one attachment. `opener.py` begins nothing new after 9.
WAIT = 120  # Seconds that Claude waits for the bot. It can have others to download first.
MOST_KEPT = 100 << 20  # Bytes for one chat. Nothing else stops a person who sends large files all day.
ABOUT = "about.json"
IMAGE, VIDEO, ZIP = "image", "video", "zip"
ONLY_PREVIEW = "This is only its small preview picture. The rest can't be opened: {problem}"
FRAMES = "These pictures are from different moments of it. Nobody has heard its sound, so don't say what is said in it."
CUT = "Not all of it is here, because it is too much."
NOT_IN_TIME = "it didn't come in time."
IS_ID = re.compile("[0-9a-f]{8}")  # Of a sticker.
NO_STICKER = "this is no id from stickers.jsonl."
INSIDE = {  # Why a file in a zip isn't opened.
    "too_large": "it is too large.",
    "other_kind": "I don't know this kind of file, or it is damaged.",
    "damaged": "it is damaged, or it takes too much to open it.",
    "empty": "nothing is in it.",
    "locked": "it has a password.",
    "zip": "it is a zip file in a zip file.",
    "not_tried": "there are too many files in there to open them all.",
}


class Found(Sent):
    """`about.json`."""

    about: Json  # For Claude.
    why: str = ""  # If Claude can see nothing of it.


class Attachments:
    def __init__(self, folder: Path) -> None:
        self.folder = folder
        folder.mkdir(mode=0o700, parents=True, exist_ok=True)
        self._turn = asyncio.Lock()  # One at a time, so that the memory of the container is enough.

    # --- what the bot asks ---

    async def give(self, chat: int, message: int, given: FileGiven, content: bytes) -> FileOpened:
        async with self._turn:
            work = self.folder / ".opening"
            shutil.rmtree(work, ignore_errors=True)
            work.mkdir(mode=0o700)
            try:
                opened = await _open(work, content) if content else {}
                kind = "" if opened.get("why") else opened.get("is_a", "")
                if given.why and kind != IMAGE:  # What should be the preview is none.
                    kind = ""
                if not kind and not given.why:
                    return FileOpened(why=opened.get("why") or "empty")
                (out := work / "out").mkdir(exist_ok=True)
                place = self._place(chat, message)
                about = {"chat": chat, "number": message, **given.about, **_for_claude(place, given, kind, opened)}
                found = Found(about=about, why="" if kind else given.why)
                write_whole(out / ABOUT, found.model_dump_json())
                shutil.rmtree(place, ignore_errors=True)
                place.parent.mkdir(mode=0o700, exist_ok=True)
                out.replace(place)
            finally:
                shutil.rmtree(work, ignore_errors=True)
            self._make_room(place)
        return FileOpened(kind=kind)

    async def forget(self, chat: int, message: int) -> None:
        async with self._turn:
            shutil.rmtree(self._place(chat, message), ignore_errors=True)
            with suppress(OSError):  # Others of this chat are there.
                self._place(chat, message).parent.rmdir()

    # --- what Claude can see ---

    def find(self, chat: int, message: int) -> Found | None:
        """None if the bot didn't give it, or if it had to make room."""
        path = self._place(chat, message) / ABOUT
        return Found.model_validate_json(path.read_bytes()) if path.exists() else None

    async def get(self, chat: int, message: int, job: Job) -> Json:
        """What Claude hears of an attachment in this job. If it isn't there, the bot brings it."""
        if (found := self.find(chat, message)) is None:
            with suppress(TimeoutError):
                await asyncio.wait_for(job.ask(lambda number: FileWanted(id=number, chat=chat, message=message)), WAIT)
            found = self.find(chat, message) or Found(
                about={"chat": chat, "number": message, "problem": NOT_IN_TIME}, why="no_answer"
            )
        if found.why and chat != CHOSEN:  # Of a sticker, only Claude has to know it.
            job.tell(FileNotSeen(chat=chat, message=message, why=found.why))
        return found.about

    async def get_sticker(self, sticker: str, job: Job) -> Json:
        """The same for a sticker of the owner, by its id."""
        if not IS_ID.fullmatch(sticker):
            return {"id": sticker, "problem": NO_STICKER}
        about = await self.get(CHOSEN, int(sticker, 16), job)
        return {"id": sticker, **{name: each for name, each in about.items() if name not in ("chat", "number")}}

    def _place(self, chat: int, message: int) -> Path:
        return self.folder / str(chat) / str(message)

    def _make_room(self, newest: Path) -> None:
        """The oldest ones of the chat go. If Claude needs one, the bot brings it again."""
        there = sorted(newest.parent.iterdir(), key=lambda each: each.stat().st_mtime)
        sizes = {each: sum(path.stat().st_size for path in each.iterdir()) for each in there if each.is_dir()}
        for each in sizes:
            if sum(sizes.values()) <= MOST_KEPT:
                return
            if each != newest:
                shutil.rmtree(each, ignore_errors=True)
                sizes = {**sizes, each: 0}


async def _open(folder: Path, content: bytes) -> Json:
    """What `opener.py` says about it. It is a process of its own with limits, so a bad attachment ends only that."""
    (folder / opener.GIVEN).write_bytes(content)
    process = await asyncio.create_subprocess_exec(
        *(
            sys.executable,
            "-P",
            "-B",
            "-m",
            "raven_agent.storage.opener",
        ),  # -P: nothing in that folder can be a module.
        cwd=folder,
        env={"PATH": os.environ["PATH"], "PYTHONPATH": str(Path(__file__).parents[2]), "LANG": "C.UTF-8"},
        stdin=asyncio.subprocess.DEVNULL,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.DEVNULL,  # An error could quote it.
        start_new_session=True,
    )
    try:
        printed, _ = await asyncio.wait_for(process.communicate(), SECONDS)
        opened: Json = json.loads(printed)
        return opened
    except TimeoutError, ValueError:
        return {"why": "damaged"}
    finally:
        with suppress(ProcessLookupError, PermissionError):  # Also what it started, such as ffmpeg.
            os.killpg(process.pid, signal.SIGKILL)
        await process.wait()


def _for_claude(place: Path, given: FileGiven, kind: str, opened: Json) -> Json:
    if not kind:
        return {"problem": given.problem}
    parts: list[Json] = opened["parts"]
    found: Json = {"kind": kind, **_paths(place, [each for each in parts if each["inside"] is None])}
    if given.why:
        return {**found, "note": ONLY_PREVIEW.format(problem=given.problem)}
    if kind == ZIP:
        found["inside"] = [
            {
                "name": each["name"],
                "size": f"{max(1, each['size'] // 1024)} kB",
                **_paths(place, [part for part in parts if part["inside"] == number]),
                **({"problem": INSIDE[each["why"]]} if each["why"] else {}),
            }
            for number, each in enumerate(opened["inside"])
        ]
        found |= {"more_files_inside": opened["left"]} if opened["left"] else {}
    notes = [*([FRAMES] if kind == VIDEO else []), *([CUT] if opened["is_cut"] else [])]
    return {**found, "note": " ".join(notes)} if notes else found


def _paths(place: Path, parts: list[Json]) -> Json:
    """One file is a `path`. Several are a list, and those of a video have their moment."""
    if len(parts) == 1 and parts[0]["at"] is None:
        return {"path": str(place / parts[0]["name"])}
    paths = [
        {"path": str(place / each["name"]), **({} if each["at"] is None else {"second": each["at"]})} for each in parts
    ]
    return {"paths": paths} if paths else {}
