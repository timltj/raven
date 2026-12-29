"""The agent alone gets attachments over its real calls, and opens them. Videos are in
`test_side_sessions_in_docker.py`, because only the image has ffmpeg."""

import asyncio
import os
from collections.abc import Iterator
from pathlib import Path

import pytest

from raven.agent.client import AgentAway, AgentClient
from raven_agent.files import attachments
from raven_interface.files import FileGiven, FileOpened
from tests.raven.fake_agent import FakeAgent
from tests.raven.made_up_files import excel, pdf, photo, powerpoint, small_jpeg, word, zipped

CHAT, NUMBER = 2001, 7
PHOTO = {"kind": "photo", "size": "3 kB"}


class Hands:
    def __init__(self, folder: Path) -> None:
        self.agent = FakeAgent(folder)
        self.agent.start()
        self.client = AgentClient(self.agent)
        self.place = folder / "files" / str(CHAT) / str(NUMBER)

    def give(self, content: bytes, number: int = NUMBER, **given: str) -> FileOpened:
        return self.client.give_file(CHAT, number, FileGiven(about=PHOTO, **given), content)

    def about(self, number: int = NUMBER) -> dict[str, object] | None:
        found = self.agent.attachments.find(CHAT, number)
        return found.about if found else None


@pytest.fixture
def hands(tmp_path: Path) -> Iterator[Hands]:
    hands = Hands(tmp_path / "agent")
    yield hands
    hands.agent.stop()


@pytest.mark.parametrize(
    ("content", "kind", "ending"),
    [(photo("LAKE"), "image", "png"), (pdf("LAKE"), "pdf", "pdf"), (b"see you at the lake", "text", "txt")],
)
def test_a_photo_a_pdf_and_a_text_are_there_as_they_are(hands: Hands, content: bytes, kind: str, ending: str) -> None:
    assert hands.give(content) == FileOpened(kind=kind)
    path = hands.place / f"1.{ending}"
    assert hands.about() == {"chat": CHAT, "number": NUMBER, "size": "3 kB", "kind": kind, "path": str(path)}
    assert path.read_bytes() == content
    assert sorted(each.name for each in hands.place.iterdir()) == [path.name, "about.json"]


def test_a_text_of_an_old_windows_is_utf_8_then(hands: Hands) -> None:
    hands.give("café".encode("cp1252"))
    assert (hands.place / "1.txt").read_text(encoding="utf-8") == "café"


def test_a_zip_and_an_office_file_become_what_is_in_them(hands: Hands) -> None:
    letter = word("MADE-UP letter")
    assert hands.give(letter).kind == "word"
    assert "MADE-UP letter" in (hands.place / "1.txt").read_text()
    content = zipped({"a/notes.txt": b"MADE-UP notes", "b.zip": zipped({"x": b"y"}), "c.bin": b"\0\1"})
    assert hands.give(content).kind == "zip"
    about = hands.about()
    assert about and about["inside"] == [
        {"name": "a/notes.txt", "size": "1 kB", "path": str(hands.place / "1.txt")},
        {"name": "b.zip", "size": "1 kB", "problem": attachments.INSIDE["zip"]},
        {"name": "c.bin", "size": "1 kB", "problem": attachments.INSIDE["other_kind"]},
    ]


@pytest.mark.parametrize(
    ("content", "kind", "words"),
    [
        (excel(May='<row r="1"><c r="A1" t="s"><v>0</v></c></row>'), "excel", ["A=Rent"]),
        (powerpoint("Hello", "Goodbye"), "powerpoint", ["Hello", "Goodbye"]),
    ],
)
def test_a_table_and_slides_become_their_words(hands: Hands, content: bytes, kind: str, words: list[str]) -> None:
    assert hands.give(content).kind == kind
    text = (hands.place / "1.txt").read_text()
    places = [text.index(each) for each in words]
    assert places == sorted(places)  # The slides as they are shown.


@pytest.mark.parametrize(
    ("content", "why"),
    [
        (b"", "empty"),
        (b"\0\1\2", "other_kind"),
        (b"PK\x03\x04 and no more", "damaged"),
        (small_jpeg(40_000, 40_000), "damaged"),  # It would need several GB once it is open.
    ],
)
def test_what_cannot_be_opened_waits_for_the_reason_of_the_bot(hands: Hands, content: bytes, why: str) -> None:
    assert hands.give(content) == FileOpened(why=why)
    assert hands.about() is None
    assert hands.give(b"", why=why, problem="a reason of the app.") == FileOpened()
    assert (hands.about() or {})["problem"] == "a reason of the app."


def test_a_preview_is_a_picture_or_nothing(hands: Hands) -> None:
    assert hands.give(small_jpeg(), why="too_large", problem="it is too large.").kind == "image"
    assert "it is too large." in str((hands.about() or {})["note"])
    assert hands.give(b"no picture", why="too_large", problem="it is too large.").kind == ""
    assert (hands.about() or {})["problem"] == "it is too large."


def test_the_same_one_again_takes_its_place_and_forgetting_leaves_nothing(hands: Hands) -> None:
    hands.give(b"one")
    hands.give(b"two")
    assert (hands.place / "1.txt").read_text() == "two"
    for _ in range(2):
        hands.client.forget_file(CHAT, NUMBER)
        assert [*(hands.agent.folder / "files").iterdir()] == []


def test_one_that_never_ends_ends_only_its_own_process(hands: Hands, monkeypatch: pytest.MonkeyPatch) -> None:
    """Something that it started goes too."""
    slow = hands.agent.folder / "slow"
    slow.mkdir()
    (slow / "raven_agent/files").mkdir(parents=True)
    (slow / "raven_agent/__init__.py").touch()
    (slow / "raven_agent/files/__init__.py").touch()
    (slow / "raven_agent/files/opener.py").write_text(
        "import subprocess, time\nfrom pathlib import Path\n"
        "child = subprocess.Popen(['sleep', '60'])\n"
        f"Path({str(slow / 'child')!r}).write_text(str(child.pid))\ntime.sleep(60)\n"
    )
    with monkeypatch.context() as patch:
        patch.setattr(attachments, "__file__", str(slow / "raven_agent/files/attachments.py"))
        patch.setattr(attachments, "SECONDS", 1)
        assert hands.give(b"slow") == FileOpened(why="damaged")
    with pytest.raises(ProcessLookupError):
        for _ in range(200):
            os.kill(int((slow / "child").read_text()), 0)
            asyncio.run(asyncio.sleep(0.01))
    assert hands.give(b"the next one").kind == "text"


def test_a_chat_has_only_so_many_bytes_and_the_newest_stay(hands: Hands, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(attachments, "MOST_KEPT", 2500)
    for number in (1, 2, 3):
        hands.give(b"x" * 1000, number)
    assert [number for number in (1, 2, 3) if hands.about(number)] == [2, 3]


def test_the_opener_gets_nothing_of_the_agents_environment(hands: Hands, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("MADE_UP_SECRET", "x")
    spy = hands.agent.folder / "spy/raven_agent/files"
    spy.mkdir(parents=True)
    (spy.parent / "__init__.py").touch()
    (spy / "__init__.py").touch()
    (spy / "opener.py").write_text("import json, os\nprint(json.dumps({'why': ' '.join(os.environ)}))")
    monkeypatch.setattr(attachments, "__file__", str(spy / "attachments.py"))
    its = hands.give(b"x").why
    assert "PATH" in its and "MADE_UP_SECRET" not in its


def test_only_numbers_are_a_place(hands: Hands) -> None:
    for path in ("/files/..%2f..%2fx/1", "/files/2001/x", "/files/-1/1"):
        with pytest.raises(AgentAway):
            hands.client._call("PUT", path, content=b"{}\n")
