"""The look at stickers: only their pictures and emojis go in."""

import asyncio
from pathlib import Path

import pytest

from raven_agent.choices import Chosen
from raven_agent.files.attachments import Attachments, Found
from raven_agent.jobs import Job, StoredJob
from raven_agent.side.look import look_at
from raven_agent.side.session import SideSessions
from raven_agent.skills import Skills
from raven_interface.events import End, Reason
from raven_interface.files import STICKERS, FileGiven
from raven_interface.work import LookAtStickers, new_id
from tests.raven.fake_sdk import FakeSdk
from tests.raven.made_up_files import PNG


def looks(folder: Path, sdk: FakeSdk, contents: dict[int, bytes], emojis: dict[int, str]) -> End:
    async def look() -> End:
        attachments = Attachments(folder / "files")
        for number, content in contents.items():
            await attachments.give(STICKERS, number, FileGiven(about={"name": "HUSH"}), content)
        chosen = Chosen(folder / "settings.json", sdk.models, Skills(folder / "work"))
        work = LookAtStickers(id=new_id(), emojis=emojis)
        return await look_at(SideSessions(sdk, chosen), attachments, Job(folder / "job", StoredJob(work=work)))

    return asyncio.run(look())


def test_claude_gets_each_picture_with_its_number_and_no_tool(tmp_path: Path) -> None:
    sdk = FakeSdk()
    answer = [{"number": 1, "shows": "a cat"}, {"number": 3, "shows": "nobody asked"}]
    sdk.side_will({"stickers": answer})
    end = looks(tmp_path, sdk, {1: PNG, 2: b"just a text"}, {1: "😂", 2: "🎉"})
    assert end.shows == {1: "a cat"} and end.why is None
    [side] = sdk.sides
    assert [each["type"] for each in side.content] == ["text", "image"] and side.text == "Sticker 1, 😂"
    assert side.options.allowed_tools == [] and "HUSH" not in str(side.content)


def test_without_a_picture_claude_isnt_asked(tmp_path: Path) -> None:
    sdk = FakeSdk()
    assert looks(tmp_path, sdk, {}, {1: "😂"}).why is Reason.FAILED and sdk.sides == []


@pytest.mark.parametrize(("stickers", "each"), [(50, 2), (1, 24)])
def test_all_pictures_fit_into_one_prompt(tmp_path: Path, stickers: int, each: int) -> None:
    sdk, attachments = FakeSdk(), Attachments(tmp_path / "files")
    paths = [{"path": str(tmp_path / f"{number}.jpg"), "second": number} for number in range(24)]
    for path in paths:
        Path(str(path["path"])).write_bytes(b"made up")
    attachments.find = lambda chat, message: Found(about={"paths": paths})  # type: ignore[method-assign]
    chosen = Chosen(tmp_path / "settings.json", sdk.models, Skills(tmp_path / "work"))
    work = LookAtStickers(id=new_id(), emojis=dict.fromkeys(range(1, stickers + 1), "😂"))
    asyncio.run(look_at(SideSessions(sdk, chosen), attachments, Job(tmp_path / "job", StoredJob(work=work))))
    assert sum(one["type"] == "image" for one in sdk.sides[0].content) == stickers * each
