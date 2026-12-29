"""A made-up export goes in, and the import fills a new volume from it.

It is written here as Telegram for Mac writes one, and not with the code of the import. Everyone in it is made up.
"""

import base64
import hashlib
import hmac
import html
import io
import json
import shutil
from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace
from zoneinfo import ZoneInfo

import pytest
from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes

from raven_import.cli import OURS, main
from tests.raven.fake_sdk import FakeSdk, Json, Side
from tests.raven.fake_telegram import OWNER
from tests.raven.world import PROFILES, World, made_up_settings

LOCAL = ZoneInfo("Australia/Perth")
PASSWORD = "p w%=9OPENSESAME"
EXPORT_ID, INDEX_ID, MEDIA_ID = bytes(range(16)), "ff" * 8, "ee" * 8
NO_PHOTO = '<div class="userpic userpic3"><div class="initials">XY</div></div>'


def packed(account: int, kind: int = 0) -> int:
    """An id as Telegram for Mac writes it: the lowest 32 bits, 3 bits for the kind of chat, and then the rest."""
    return account % 2**32 + kind * 2**32 + account // 2**32 * 2**35


def forwarded(name: str, text: str, author: int = 555) -> str:
    """The content of a message that is a forwarded post."""
    return (
        '<div class="pull_left forwarded userpic_wrap"><img class="userpic" '
        f'src="photos/author_{author}.jpg"/></div>'
        f'<div class="forwarded body"><div class="from_name">\n{html.escape(name)} '
        '<span class="date details" title="1 May 2020, 09:00:00">1 May 2020</span>\n</div>'
        f'<div class="text">\n{html.escape(text)}\n</div></div>'
    )


def block(kind: str, href: str, title: str, status: str, thumb: str = "") -> str:
    """How Telegram for Mac writes what it shows with no picture of its own, and all that it left out. Without `href`,
    the file isn't in the export. From `mediaBlock` in
    https://github.com/TelegramOrg/telegram-macos/blob/master/packages/ChatExportUI/Sources/ChatExportUI/ChatExportHtmlWriter.swift"""
    tag, its = ("a", f' href="{html.escape(href)}"') if href else ("div", "")
    fill = f'<img class="thumb pull_left" src="{thumb}">' if thumb else '<div class="fill pull_left"></div>'
    below = f'<div class="status details">{html.escape(status)}</div>\n' if status else ""
    return (
        f'<div class="media_wrap clearfix">\n<{tag} class="media clearfix pull_left{" block_link" if href else ""} '
        f'media_{kind}"{its}>\n{fill}\n<div class="body">\n<div class="title bold">{html.escape(title)}</div>\n'
        f"{below}</div>\n</{tag}>\n</div>\n"
    )


NOT_INCLUDED = "Not included, change data exporting settings to download."
# The folder of each kind, and the ending that Telegram gives a file without a name.
FOLDERS = {
    "photo": ("photos", "jpg"),
    "video": ("video_files", "mp4"),
    "gif": ("gifs", "mp4"),
    "video message": ("round_video_messages", "mp4"),
    "sticker": ("stickers", "webp"),
    "voice message": ("voice_messages", "ogg"),
    "song": ("files", "mp3"),
    "file": ("files", "bin"),
}


def attached(kind: str, href: str, thumb: str, name: str, about: str) -> str:
    """The part of a message with an attachment. `about` is its length or its size, as Telegram writes it. From
    `renderMedia` in the same file."""
    main, small = html.escape(href or thumb), html.escape(thumb)
    play = '<div class="video_play_bg"><div class="video_play"></div></div>'
    play += f'<div class="video_duration details">{about}</div>' if about else ""
    if kind == "photo":
        if not href:
            return block("photo", "", "Photo", NOT_INCLUDED)
        return f'<a class="photo_wrap clearfix pull_left" href="{main}"><img class="photo" src="{main}"></a>\n'
    if kind == "sticker":
        if not main:
            return block("photo", "", f"Sticker {name}".strip(), "")
        return f'<a class="sticker_wrap clearfix pull_left" href="{main}"><img class="sticker" src="{main}"></a>\n'
    if kind in ("video", "video message"):
        if not thumb:
            missing = NOT_INCLUDED if kind == "video" and not href else ""
            return block("video", href, kind.capitalize(), about or missing)
        its = "video_file_wrap clearfix pull_left" + (" round" if kind == "video message" else "")
        return f'<a class="{its}" href="{main}"><img class="video_file" src="{small}">{play}</a>\n'
    if kind == "gif":
        if not thumb:
            return block("video", href, "GIF", "" if href else NOT_INCLUDED)
        return f'<a class="animated_wrap clearfix pull_left" href="{main}"><img class="animated" src="{small}"></a>\n'
    if kind == "voice message":
        return block("voice_message", href, "Voice message", about)
    if kind == "song":
        return block("audio_file", href, name or "Audio", about)
    return block("file", href, name or "File", about, thumb)


@dataclass
class Said:
    number: int
    sender: int
    when: str
    text: str  # A text in <...> is raw HTML.
    via: str = ""  # The bot that helped to make it.


@dataclass
class Chat:
    title: str
    names: dict[int, str]  # The full name of each sender.
    has_photo: bool = True
    kind: int = 0  # A person.
    said: list[Said] = field(default_factory=list)
    files: dict[str, bytes] = field(default_factory=dict)  # By their path in the folder of the chat.


class Export:
    """What Telegram for Mac writes: encrypted pages of HTML, and media."""

    def __init__(self) -> None:
        self.id = EXPORT_ID
        self.owner = OWNER
        self.owner_has_no_photo_in: set[int] = set()  # In these chats.
        self.chats: dict[int, Chat] = {}
        self.page_size = 1000
        self.part_size = 1 << 20
        self.sizes: dict[bytes, int] = {}  # What the list of the files says about a content, if that is wrong.

    def chat(self, person: int, name: str = "") -> Chat:
        """The chat with someone, or a new one."""
        name = name or " ".join(PROFILES.get(person, (f"Nobody{person}",)))
        return self.chats.setdefault(person, Chat(name, {person: name}))

    def says(self, person: int, sender: int, number: int, when: str, text: str, via: str = "") -> None:
        """A message in the chat with a person."""
        self.chat(person).said.append(Said(number, sender, when, text, via))

    def sends(
        self,
        person: int,
        sender: int,
        number: int,
        when: str,
        kind: str,
        content: bytes | None = None,
        preview: bytes | None = None,
        name: str = "",
        about: str = "",
        text: str = "",
    ) -> str:
        """A message with an attachment in the chat with a person. Without `content`, Telegram left it out. Returns its
        path in the folder of the chat."""
        chat, (folder, ending) = self.chat(person), FOLDERS[kind]
        path = f"{folder}/{number}_{name.replace('/', '_') if '.' in name else f'file_{number}_0.{ending}'}"
        if kind == "photo":
            path = f"photos/photo_{number}_0.jpg"
        thumb = f"thumbs/thumb_{number}_0.jpg" if preview is not None else ""
        if content is not None:
            chat.files[path] = content
        if preview is not None:
            chat.files[thumb] = preview
        said = f'<div class="text">\n{html.escape(text)}\n</div>\n' if text else ""
        its = attached(kind, path if content is not None else "", thumb, name, about)
        chat.said.append(Said(number, sender, when, f"{its}{said}"))
        return path

    def write(self, folder: Path) -> None:
        shutil.rmtree(folder, ignore_errors=True)
        pages: dict[str, str | bytes] = {
            "contacts.html": '<div class="page_header"><div class="name bold">Contacts</div></div>'
        }
        for place, (person, chat) in enumerate(self.chats.items(), start=1):
            for number, start in enumerate(range(0, len(chat.said), self.page_size), start=1):
                name = f"messages{number if number > 1 else ''}.html"
                pages[f"chats/{place:02}_{chat.title}/{name}"] = self._page(
                    chat, start, person in self.owner_has_no_photo_in
                )
            pages |= {f"chats/{place:02}_{chat.title}/{path}": content for path, content in chat.files.items()}
        encrypt(folder, dict(reversed(pages.items())), self.part_size, export_id=self.id, sizes=self.sizes)

    def _page(self, chat: Chat, start: int, owner_has_no_photo: bool) -> str:
        parts = [
            f'<div class="page_header"><div class="name bold">\n{html.escape(chat.title)}\n</div></div>',
            '<div class="history"><div class="message service" id="message-1"><div class="body details">\n',
            "1 December 2026\n</div></div>",
        ]
        before = chat.said[start - 1].sender if start else None
        for each in chat.said[start : start + self.page_size]:
            at = datetime.fromisoformat(each.when)
            joined = each.sender == before
            parts.append(
                f'<div class="message default clearfix{" joined" if joined else ""}" id="message{each.number}">'
            )
            if not joined:
                sender = packed(self.owner) if each.sender == OWNER else packed(each.sender, chat.kind)
                photo = f'<img class="userpic" src="photos/author_{sender}.jpg"/>'
                has_photo = not owner_has_no_photo if each.sender == OWNER else chat.has_photo
                parts.append(f'<div class="pull_left userpic_wrap">{photo if has_photo else NO_PHOTO}</div>')
            title = f"{at.day} {at:%B %Y, %H:%M:%S}"
            parts.append(f'<div class="body"><div class="pull_right date details" title="{title}">{at:%H:%M}</div>')
            if not joined:
                name = {OWNER: "Theo Ownsurname", **chat.names}[each.sender] + each.via
                parts.append(f'<div class="from_name">\n{html.escape(name)}\n</div>')
            text = each.text if each.text.startswith("<") else f'<div class="text">\n{html.escape(each.text)}\n</div>'
            parts.append(
                f'<div class="reply_to details">In reply to <a href="#">this message</a></div>{text}</div></div>'
            )
            before = each.sender
        return "".join(parts) + "</div>"


def encrypt(
    folder: Path,
    pages: Mapping[str, str | bytes],
    part_size: int = 1 << 20,
    index: object = None,
    export_id: bytes = EXPORT_ID,
    sizes: Mapping[bytes, int] | None = None,
) -> None:
    """Write an export with these files and a photo. `index` replaces the list of the files."""
    folder.mkdir()
    salt = b"s" * 16
    master = hashlib.pbkdf2_hmac("sha256", PASSWORD.encode(), salt, 1000)
    key = hmac.digest(master, b"TGX1 encryption key\x01", "sha256")
    mac = hmac.digest(master, b"TGX1 authentication key\x01", "sha256")

    def write(file_id: str, data: bytes) -> int:
        parts = [data[start : start + part_size] for start in range(0, max(1, len(data)), part_size)]
        for number, part in enumerate(parts):
            counter = bytes.fromhex(file_id) + number.to_bytes(4) + bytes(4)
            sealed = counter + Cipher(algorithms.AES(key), modes.CTR(counter)).encryptor().update(part)
            is_last = bytes([number == len(parts) - 1])
            header = b"TGX1" + export_id + bytes.fromhex(file_id) + number.to_bytes(4) + is_last
            text = base64.b64encode(sealed + hmac.digest(mac, header + sealed, "sha256")).decode()
            path = folder / "data" / file_id[:2] / f"{file_id}.{number}.js"
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(f'tgx("{file_id}",{number},"{text}");\n')
        return len(parts)

    files = [["photos/author_2001.jpg", MEDIA_ID, 5, write(MEDIA_ID, b"PHOTO")]]
    for number, (name, text) in enumerate(pages.items(), start=1):
        file_id, data = f"{number:016x}", text.encode() if isinstance(text, str) else text
        files.append([name, file_id, (sizes or {}).get(data, len(data)), write(file_id, data)])
    listed = json.dumps(index or {"v": 1, "entry": "messages.html", "files": files}).encode()
    config = {
        "format": 1,
        "export": export_id.hex(),
        "index": {"id": INDEX_ID, "chunks": write(INDEX_ID, listed)},
        "kdf": {
            "salt": base64.b64encode(salt).decode(),
            "iterations": 1000,
            "check": hmac.digest(mac, b"TGX1 password check" + export_id, "sha256").hex(),
        },
    }
    (folder / "Telegram Export.html").write_text(
        f'<script type="application/json" id="tgx-config">{json.dumps(config)}</script>'
    )


def asked(side: Side) -> Json:
    """The data that Claude got."""
    data: Json = json.loads(side.text)
    return data


class Move:
    """The whole way from the export to the app that starts on the new volume."""

    def __init__(self, folder: Path, capsys: pytest.CaptureFixture[str], patch: pytest.MonkeyPatch) -> None:
        self.folder = folder
        self.export = Export()
        self.place = folder / f"Mira Testsurname {PASSWORD}"
        self.host = folder / "host"
        self.data = folder / "new"
        self.host.mkdir()
        self.printed = ""
        self._worlds = 0
        self._capsys = capsys
        self._patch = patch
        self.sdk = FakeSdk()  # Its side sessions read the chats.
        self.now = datetime(2026, 12, 26, 12, tzinfo=LOCAL).timestamp()
        self.me = World(folder / "world0").me
        patch.setitem(OURS, "sdk", lambda settings: self.sdk)
        self.settings: dict[str, str] = {}  # See `made_up_settings`.
        patch.setattr("raven_import.cli.read_settings", lambda path: made_up_settings(**self.settings))
        patch.setattr("raven_import.reading.sleep", self._sleep)
        patch.setattr("raven_import.times.time", SimpleNamespace(time=lambda: self.now))

    async def _sleep(self, seconds: float) -> None:
        self.now += seconds

    @property
    def people(self) -> Path:
        return self.host / "raven-import/people.txt"

    def claude_learns(self, *memories: str) -> None:
        """Claude writes these texts, one for each chat that it reads. For all others, it finds nothing."""
        for text in memories:
            self.sdk.side_will({"memory": text, "gone": []})

    @property
    def read(self) -> list[int]:
        """How many messages Claude got in each side session."""
        return [len(asked(side)["messages"]) for side in self.sdk.sides]

    def save(self) -> None:
        self.export.write(self.place)

    def run(self, step: str, which: str = "") -> str:
        """Do one step on the files as they are. Returns what it printed. `which` is the last line of the input."""
        password = [] if step == "finish" else [PASSWORD]
        typed = "\n".join([str(self.place), *password, which])
        return self.command(*self.arguments(step), typed=f"{typed}\n")

    def arguments(self, step: str) -> list[str]:
        paths = {"host": self.host, "data": self.data, "me": self.me}
        needs = {
            "list": ("host",),
            "fill": ("host", "data"),
            "two": ("data", "me"),
            "rest": ("data", "me"),
            "again": ("data",),
            "finish": ("host", "data"),
        }
        return [step, *(part for name in needs[step] for part in (f"--{name}", str(paths[name])))]

    def command(self, *args: str, typed: str | None = None) -> str:
        """`typed` is what comes on the input: the folder of the export and its password."""
        text = ""
        typed = f"{self.place}\n{PASSWORD}\n" if typed is None else typed
        self._patch.setattr("sys.stdin", io.StringIO(typed))
        try:
            main(list(args))
        except SystemExit as stopped:
            text = f"REFUSED {stopped.code}"
        out, err = self._capsys.readouterr()
        self.printed += out + err + text
        return out + err + text

    def owner_checks(self, *stay_out: str) -> None:
        """They delete the lines of these people, and the line that says that they haven't looked yet."""
        lines = self.people.read_text().splitlines()
        gone = ("NOT CHECKED", *stay_out)
        self.people.write_text("".join(f"{line}\n" for line in lines if not line.startswith(gone)))

    def fill(self, *stay_out: str) -> None:
        """All steps until the app can start."""
        self.save()
        for step in ("list", "fill", "two", "rest"):
            assert "REFUSED" not in self.run(step)
            if step == "list":
                self.owner_checks(*stay_out)

    def start_again(self) -> None:
        """Without a list and a new volume."""
        shutil.rmtree(self.people.parent)
        shutil.rmtree(self.data)

    def start(self, data: Path | None = None, **settings: str) -> World:
        """The app starts on the new volume, and the owner pairs their account and connects the bot, as anyone does."""
        self._worlds += 1
        world = World(self.folder / f"world{self._worlds}")
        world.data = data or self.data
        world.settings = settings
        world.log.clear()
        world.printed.clear()
        world.start()
        return world.ready()

    def given(self, person: int) -> list[tuple[str, str]]:
        """What Claude gets of a chat once the person writes "NEW", without that message. The app starts on a copy."""
        copy = self.folder / f"copy{self._worlds}"
        shutil.copytree(self.data, copy)
        world = self.start(copy)
        world.draft("ok", person=person, text="NEW")
        # At the start, Claude already looks at a chat that waits or that has something new, and the session goes on.
        requests = [each for each in world.claude.requests if each.data["person"] == PROFILES[person][0]]
        messages = [(each["by"], each["text"]) for request in requests for each in request.data["messages"]]
        assert messages[-1][1] == "NEW"
        return messages[:-1]

    def stored(self) -> str:
        """Every byte outside of the export."""
        files = [path for top in (self.data, self.host) for path in sorted(top.rglob("*")) if path.is_file()]
        return "\n".join(f"{path.relative_to(self.folder)}\n{path.read_text(errors='ignore')}" for path in files)
