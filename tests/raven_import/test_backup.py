"""The backup in one encrypted file, and the way back. The script around it is in `container/test_backup_in_docker.py`."""

import io
import itertools
import os
import shutil
import tarfile
from collections.abc import Callable, Iterator
from functools import cache
from pathlib import Path

import pytest

from raven.core import version
from raven.core.version import WrongVersion
from raven_import import backup
from raven_import.backup import work as do_step
from raven_import.refused import Refused
from tests.raven.cards import card
from tests.raven.fake_sdk import Uses
from tests.raven.made_up_files import photo
from tests.raven.world import MIRA, World

PASSWORD = b"open sesame \xc3\xa9 7\n"
ENV = "RAVEN_TELEGRAM_TOKEN=12:PRIVATE-TOKEN\n"
Files = dict[str, bytes]


def work(step: str, typed: bytes, data: Path) -> bytes:
    return do_step(step, typed, data, agent_of(data))


def agent_of(data: Path) -> Path:
    """The volume of the agent beside this data. Docker makes an empty one."""
    agent = data.with_name(f"{data.name} of the agent")
    agent.mkdir(exist_ok=True)
    return agent


def host_files(**more: str) -> bytes:
    """What `tar` makes of `.env` and `me/`."""
    packed = io.BytesIO()
    with tarfile.open(fileobj=packed, mode="w") as pack:
        for name, text in {".env": ENV, "me/voice.md": "PRIVATE-VOICE", **more}.items():
            member = tarfile.TarInfo(name)
            member.size = len(text)
            pack.addfile(member, io.BytesIO(text.encode()))
    return packed.getvalue()


def unpacked(packed: bytes) -> Files:
    with tarfile.open(fileobj=io.BytesIO(packed)) as pack:
        return {each.name: file.read() for each in pack if (file := pack.extractfile(each))}


def files(data: Path) -> Files:
    """All but the file that stands for a running app."""
    return {
        path.relative_to(data).as_posix(): path.read_bytes()
        for path in sorted(data.rglob("*"))
        if path.is_file() and path.name != "run.lock"
    }


def both(data: Path) -> Files:
    return files(data) | {f"agent/{name}": text for name, text in files(agent_of(data)).items()}


@pytest.fixture(autouse=True)
def one_key(monkeypatch: pytest.MonkeyPatch) -> None:
    """It takes a third of a second on purpose, so each one is made once."""
    monkeypatch.setattr(backup, "_key", cache(backup._key))


@pytest.fixture
def world(tmp_path: Path) -> Iterator[World]:
    world = World(tmp_path).ready()
    yield world
    assert world.not_tapped() == []


@pytest.fixture
def small(tmp_path: Path) -> Path:
    data = tmp_path / "small"
    (data / "chats/2001").mkdir(parents=True)
    (data / "app.json").write_text('{"secret": "PRIVATE-SECRET"}')
    (data / "chats/2001/history.jsonl").write_text("PRIVATE-WORDS\n")
    (data / "version").write_text("1\n")
    (data / "run.lock").touch()
    return data


@pytest.fixture
def saved(small: Path) -> bytes:
    return work("save", PASSWORD + host_files(), small)


def test_the_bot_goes_on_where_it_was(world: World, tmp_path: Path) -> None:
    world.draft("PRIVATE-DRAFT")
    before = files(world.data)
    saved = work("save", PASSWORD + host_files(), world.data)
    assert files(world.data) == before
    new = tmp_path / "on another host"
    new.mkdir()
    assert work("fill", PASSWORD + saved, new) == b""
    assert files(new) == {**before, "version": f"{version.VERSION}\n".encode()}

    world.data = new
    world.start()
    world.settle()
    assert len(world.cards()) == 1 and len(world.claude.requests) == 1  # Nothing is written or shown again.
    world.tap("Send")
    assert world.got() == ["PRIVATE-DRAFT"]


def test_the_agent_goes_on_where_it_was_and_the_bot_brings_the_attachments_again(tmp_path: Path) -> None:
    world = World(tmp_path).ready()
    try:
        world.writes(MIRA, "dinner at 7?")
        photo_of_her = world.sends_file(MIRA, photo("LAKE"))["message_id"]
        world.agent.sdk.will([card(world, MIRA, "sure, 7"), "Here it is."])
        world.types("tell mira yes")
        its = world.agent.folder / "work"
        (its / "memory/plants.md").write_text("PRIVATE-MEMORY\n")
        (its / ".claude/skills/plan-a-trip").mkdir()
        (its / ".claude/skills/plan-a-trip/SKILL.md").write_text("PRIVATE-SKILL\n")
        world.agent.stop()
        saved = do_step("save", PASSWORD + host_files(), world.data, world.agent.folder)

        new, new_agent = tmp_path / "new", tmp_path / "new agent"
        new.mkdir()
        new_agent.mkdir()
        do_step("fill", PASSWORD + saved, new, new_agent)
        assert not (new_agent / "files").exists()
        for name in ("conversation.json", "work/memory/plants.md", "work/.claude/skills/plan-a-trip/SKILL.md"):
            assert (new_agent / name).read_bytes() == (world.agent.folder / name).read_bytes()

        world.data, world.agent.folder, world.agent.chats = new, new_agent, new / "history"
        world.agent.start()
        world.start()
        world.settle()
        assert world.agent.attachments.find(MIRA, photo_of_her)  # Also before Claude asks: a draft needs it.
        world.tap("Send")
        assert world.got() == ["sure, 7"]
        world.agent.sdk.will([Uses("get_file", lambda: {"chat": MIRA, "number": photo_of_her}), "A lake."])
        world.types("what is in her photo?")
        world.agent_goes_on()
        world.settle()
        assert '"kind": "image"' in world.agent.sdk.heard[-1] and world.told[-1] == "A lake."
        assert len(world.agent.sdk.sessions) == 1  # The same conversation.
    finally:
        world.agent.stop()


def test_of_the_agent_a_backup_has_all_but_what_comes_again(small: Path, tmp_path: Path) -> None:
    agent, new = agent_of(small), tmp_path / "new"
    kept = ("config/projects/one.jsonl", "home/notes.txt", "jobs/1.json", "settings.json", "work/memory/MEMORY.md")
    for name in (*kept, "files/2001/7/1.png", "home/.cache/x/mcp-logs-raven/1.txt"):
        (agent / name).parent.mkdir(parents=True, exist_ok=True)
        (agent / name).write_text(f"PRIVATE {name}")
    os.link(agent / "settings.json", agent / "work/the same file")
    (agent / "work/drafting").symlink_to("/app/src")
    (agent / "work/.secret").symlink_to("../../small/app.json")
    os.mkfifo(agent / "work/pipe")
    saved = work("save", PASSWORD + host_files(), small)
    new.mkdir()
    work("fill", PASSWORD + saved, new)
    assert files(agent_of(new)) == {
        **{name: f"PRIVATE {name}".encode() for name in kept},
        "work/the same file": b"PRIVATE settings.json",
    }
    assert not any(path.is_symlink() for path in agent_of(new).rglob("*"))


def test_a_backup_from_before_the_agent_leaves_nothing_of_a_newer_one(saved: bytes, small: Path) -> None:
    """So the agent takes the memory from the bot, as at its first start."""
    agent = agent_of(small)
    (agent / "work/.claude/skills/new").mkdir(parents=True)
    for name in ("conversation.json", ".hidden", "work/.claude/skills/new/SKILL.md"):
        (agent / name).write_text("NEWER")
    (agent / "work/link").symlink_to(small)
    work("fill", PASSWORD + saved, small)
    assert list(agent.iterdir()) == [] and (small / "app.json").exists()


def test_the_settings_and_the_texts_come_back_as_they_were(saved: bytes, small: Path) -> None:
    assert unpacked(work("open", PASSWORD + saved, small)) == {".env": ENV.encode(), "me/voice.md": b"PRIVATE-VOICE"}


def test_the_file_shows_nothing_and_two_are_never_the_same(saved: bytes, small: Path) -> None:
    assert b"PRIVATE" not in saved and b"history" not in saved
    assert work("save", PASSWORD + host_files(), small).split()[3:] != saved.split()[3:]


def refused(step: str, typed: bytes, data: Path) -> str:
    before = files(data)
    with pytest.raises((Refused, WrongVersion)) as why:
        work(step, typed, data)
    assert files(data) == before and sorted(path.name for path in data.iterdir()) == sorted(
        {*(name.split("/")[0] for name in before), "run.lock"}
    )
    return str(why.value)


@pytest.mark.parametrize("step", ["open", "fill"])
def test_a_wrong_password_and_a_cut_or_changed_file_are_refused_before_anything_is_written(
    saved: bytes, small: Path, step: str
) -> None:
    head = saved.index(b"\n") + 1
    changed = [bytearray(saved) for _ in range(3)]
    for each, place in zip(changed, (head - 5, head + 40, len(saved) - 30), strict=True):
        each[place] = ord("A") if each[place] != ord("A") else ord("B")
    for typed in (b"open sesame\n", b"\n"):
        assert refused(step, typed + saved, small)
    for file in (saved[:-1], saved[: len(saved) // 2], saved[:head], *map(bytes, changed)):
        assert "password" in refused(step, PASSWORD + file, small)
    for file in (b"", b"PK\x03\x04 another file", saved[3:]):
        assert "no backup" in refused(step, PASSWORD + file, small)


def test_a_backup_of_a_newer_app_is_refused_before_anything_is_written(
    small: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    newer = version.VERSION + 1
    (small / "version").write_text(f"{newer}\n")
    with monkeypatch.context() as patch:
        patch.setattr(version, "VERSION", newer)
        saved = work("save", PASSWORD + host_files(), small)
    (small / "version").write_text("1\n")
    for step in ("open", "fill"):
        assert "newer Raven" in refused(step, PASSWORD + saved, small)


def test_there_is_no_backup_without_data_settings_or_a_password(small: Path, tmp_path: Path) -> None:
    empty = tmp_path / "empty"
    empty.mkdir()
    with pytest.raises(Refused, match="no data"):
        work("save", PASSWORD + host_files(), empty)
    assert refused("save", PASSWORD, small) and refused("save", PASSWORD + host_files()[:700], small)
    assert "12" in refused("save", b"too short\n" + host_files(), small)
    (small / "version").write_text("not whole\n")
    assert "restore" in refused("save", PASSWORD + host_files(), small)


def test_what_was_there_goes_only_when_all_of_the_backup_is_on_the_disk(
    small: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """At each place where the disk can be full or the power can go, the old data is whole, or the app doesn't start."""
    new, old = tmp_path / "new", tmp_path / "old"
    new.mkdir()
    (agent_of(small) / "conversation.json").write_text("PRIVATE-SESSION")
    saved = work("save", PASSWORD + host_files(), small)
    work("fill", PASSWORD + saved, new)
    whole = both(new)
    assert "agent/conversation.json" in whole

    def fill_until(stop: int) -> bool:
        """Put the backup over other data. The disk is full at this call. False if there are fewer calls."""
        (old / "chats/2002").mkdir(parents=True)
        for name in ("app.json", "chats/2002/history.jsonl"):
            (old / name).write_text("OLD")
        (agent_of(old) / "settings.json").write_text("OLD")
        calls = itertools.count()

        def full(does: Callable[..., object]) -> Callable[..., object]:
            def call(*args: object, **more: object) -> object:
                if next(calls) >= stop:
                    raise OSError("the disk is full")
                return does(*args, **more)

            return call

        with monkeypatch.context() as patch:
            for name in ("replace", "mkdir", "unlink", "rmdir", "fsync"):
                patch.setattr(os, name, full(getattr(os, name)))
            try:
                work("fill", PASSWORD + saved, old)
            except OSError:
                return True
        return False

    left = list[str]()
    while fill_until(len(left)):
        now = {name: text for name, text in both(old).items() if not name.startswith((".", "agent/."))}
        if now.get("version") == b"not whole\n":
            left.append("does not start")
        elif now == whole:
            left.append("new")
        else:
            assert now == dict.fromkeys(("app.json", "chats/2002/history.jsonl", "agent/settings.json"), b"OLD")
            left.append("old")
        work("fill", PASSWORD + saved, old)  # The same step again does the rest.
        assert both(old) == whole
        shutil.rmtree(old)
        shutil.rmtree(agent_of(old))
    assert both(old) == whole
    assert [name for name, _ in itertools.groupby(left)] == ["old", "does not start", "new"]
