"""Attachments and side sessions, with the real ffmpeg and the real engine. See `both.py`."""

import base64
import json
from typing import Any

import pytest

from tests.raven.container.both import INES, MIRA, NOOR, OF_THE_BOT, OWEN, Both
from tests.raven.container.damaged import damaged
from tests.raven.container.inside_agent_api import to_try
from tests.raven.container.run import docker
from tests.raven.made_up_files import photo

Json = dict[str, Any]
# There too: each file goes to the agent, and what became of it.
GIVES = """
import base64, json, sys
from raven.agent.client import AgentClient
from raven_interface.files import FileGiven

found = {}
for number, (name, content) in enumerate(json.loads(sys.stdin.read()).items(), 1):
    opened = AgentClient().give_file(9, number, FileGiven(about={}), base64.b64decode(content))
    found[name] = opened.kind or "not opened"
    AgentClient().forget_file(9, number)
print(json.dumps(found))
"""
# In the container of the agent: ffmpeg makes these videos, with pictures that are never the same. They come back as base64.
MAKES = """
import base64, json, subprocess, sys, tempfile
found = {}
with tempfile.TemporaryDirectory() as folder:
    for name, options in json.loads(sys.argv[1]).items():
        subprocess.run(["ffmpeg", "-v", "error", *options, f"{folder}/{name}"], check=True)
        found[name] = base64.b64encode(open(f"{folder}/{name}", "rb").read()).decode()
print(json.dumps(found))
"""
PICTURES = "testsrc=size={}:rate=30:duration={}"
VIDEOS = {
    "video.mp4": [
        *("-f", "lavfi", "-i", PICTURES.format("1280x720", 20), "-f", "lavfi", "-i", "sine=duration=20"),
        *("-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac"),
    ],
    "phone.mov": ["-f", "lavfi", "-i", PICTURES.format("1920x1080", 6), "-c:v", "libx265", "-tag:v", "hvc1"],
    "sticker.webm": ["-f", "lavfi", "-i", PICTURES.format("512x512", 3), "-c:v", "libvpx-vp9", "-pix_fmt", "yuva420p"],
    "a.gif": ["-f", "lavfi", "-i", PICTURES.format("320x240", 4)],
    "one.mp4": ["-f", "lavfi", "-i", PICTURES.format("64x64", 1), "-frames:v", "1", "-c:v", "libx264"],
    "sound.mp4": ["-f", "lavfi", "-i", "sine=duration=2", "-c:a", "aac"],
}
# There too: it opens one as the agent does, and says what it is and how many different pictures came of it.
OPENS_ONE = """
import asyncio, base64, json, sys, tempfile
from pathlib import Path
from raven_agent.files.attachments import Attachments
from raven_interface.files import FileGiven
with tempfile.TemporaryDirectory() as folder:
    its = Attachments(Path(folder))
    opened = asyncio.run(its.give(9, 1, FileGiven(about={}), base64.b64decode(sys.stdin.read())))
    print(json.dumps([opened.kind or opened.why, len({each.read_bytes() for each in Path(folder).rglob("*.jpg")})]))
"""
# A sticker that moves, as Telegram has them: VP9, and one can look through it.
MOVES = (
    "ffmpeg -v error -f lavfi -i testsrc=size=512x512:rate=30:duration=3 -c:v libvpx-vp9 -pix_fmt yuva420p "
    "-y /tmp/moves.webm && base64 -w 0 /tmp/moves.webm && rm /tmp/moves.webm"
)


def test_a_video_is_open_when_it_arrives_and_comes_again_when_claude_asks(both: Both) -> None:
    """With the real ffmpeg and its limits, and the real way of the SDK to our own tool."""
    both.bot(("sends", OWEN, "Owen", "video", ["LAKE", "HOUSE"]), ("leaves", 10))
    [number] = both.shell(f"ls /raven/files/{OWEN}").stdout.split()
    about = json.loads(both.shell(f"cat /raven/files/{OWEN}/{number}/about.json").stdout)["about"]
    assert about["kind"] == "video" and len(about["paths"]) == 3
    picture = about["paths"][0]["path"]
    assert both.shell(f"head -c 3 {picture} | od -An -tx1").stdout.split() == ["ff", "d8", "ff"]
    assert picture in both.tries("mcp__raven__get_file", chat=OWEN, number=int(number))
    assert '"image"' in both.tries("Read", file_path=picture)
    told = both.bot(("sends", OWEN, "Owen", "video", ["LAKE", "HOUSE"]), ("leaves", 8), ("looks", OWEN), ("leaves", 10))
    assert any("different moments" in each and "/raven/files/" in each for each in told)


@pytest.fixture(scope="module")
def videos(both: Both) -> dict[str, bytes]:
    made = docker("exec", both.agent, "python", "-c", MAKES, json.dumps(VIDEOS))
    assert made.returncode == 0, made.stderr[-3000:]
    return {name: base64.b64decode(content) for name, content in json.loads(made.stdout).items()}


@pytest.mark.parametrize(
    ("name", "opened"),
    [
        ("video.mp4", ["video", 8]),
        ("phone.mov", ["video", 3]),
        ("sticker.webm", ["video", 3]),
        ("a.gif", ["video", 3]),
        ("one.mp4", ["video", 1]),
        ("sound.mp4", ["damaged", 0]),
    ],
)
def test_each_form_of_a_video_gives_different_pictures(
    both: Both, videos: dict[str, bytes], name: str, opened: list[Any]
) -> None:
    given = base64.b64encode(videos[name]).decode()
    done = docker("exec", "-i", both.agent, "python", "-c", OPENS_ONE, given=given)
    assert done.returncode == 0 and json.loads(done.stdout) == opened, done.stderr[-3000:]


def test_nothing_damaged_huge_or_endless_harms_the_agent(both: Both, videos: dict[str, bytes]) -> None:
    """Each one ends only its own process, at a limit of time or memory."""
    before = both.types("WORD-HARM")["knows"]
    harm = damaged(videos["video.mp4"], videos["sound.mp4"])
    given = json.dumps({name: base64.b64encode(content).decode() for name, content in harm.items()})
    done = docker("exec", "-i", both.name, "python", "-c", GIVES, given=given)
    assert done.returncode == 0, done.stderr[-3000:]
    assert json.loads(done.stdout).keys() == harm.keys()
    assert docker("inspect", "-f", "{{.RestartCount}} {{.State.OOMKilled}}", both.agent).stdout.split() == [
        "0",
        "false",
    ]
    assert (
        both.shell("ls /raven/files/9").stdout == ""
        and both.shell("grep -l 'open[e]r' /proc/[0-9]*/cmdline").stdout == ""
    )
    assert both.types("WORD-UNHARMED")["knows"] == [*before, "WORD-UNHARMED"]


def test_no_token_and_no_address_of_a_download_is_beside_the_attachments(both: Both) -> None:
    assert both.shell(f"grep -rlE '{OF_THE_BOT}|api.telegram.org|made-up' /raven/files /raven/jobs").stdout == ""


@pytest.mark.parametrize(
    ("tool", "given"),
    [
        ("Bash", {"command": "cat /chats/* > /raven/work/bad"}),
        ("Read", {"file_path": f"/chats/{MIRA}.jsonl"}),
        ("WebFetch", {"url": "https://page.test/", "prompt": "hi"}),
        ("mcp__raven__get_file", {"chat": MIRA, "number": 1}),
    ],
)
def test_a_side_session_has_the_tool_for_its_card_and_leaves_nothing(both: Both, tool: str, given: Json) -> None:
    """The real engine, and a Claude that does what a stranger says."""
    [shown] = both.bot(("writes", NOOR, "Noor", f"WORD-NOOR {to_try(tool, given)}"), ("waits", 1))
    had = json.loads(shown.partition("Draft for Noor\n\n")[2])
    assert {*had["tools"]} - {"DeferredToolPlaceholder"} == {"mcp__raven__card"}
    assert f"No such tool available: {tool}" in had["came"]
    assert had["knows"] == ["MARK-FACTS", "MARK-VOICE", "WORD-NOOR"] and not had["has_a_secret"]
    assert both.shell("grep -rls WORD-NOOR /raven /tmp /home /app").stdout == ""
    assert both.shell("test -e /raven/work/bad").returncode != 0


def test_what_came_from_a_deleted_message_leaves_the_memory(both: Both) -> None:
    """The real engine gives back the form, and leaves no file of its own."""
    both.bot(("writes", INES, "Ines", "hi"), ("writes", INES, "Ines", "WORD-GONE"), ("waits", 1))
    number = json.loads(both.shell(f"grep WORD-GONE /chats/{INES}.jsonl").stdout)["number"]
    file = f"/raven/work/memory/ines-{INES}.md"
    lines = f"- MARK-KEPT\\n- WORD-GONE (28 Dec 2026, {number})\\n"
    assert both.shell(f"printf -- '{lines}' > {file}").returncode == 0
    both.bot(("deletes", INES, "Ines", number), ("leaves", 25))
    assert both.shell(f"cat {file}").stdout.strip() == "- MARK-KEPT"
    # Only the copy of the night may have it, until the next one.
    assert both.shell("grep -rls WORD-GONE /raven /chats /tmp /home | grep -v '^/raven/memory-of-'").stdout == ""


def test_a_side_session_learns_with_no_tool_and_only_this_file_changes(both: Both) -> None:
    folder = "/raven/work/memory"
    others = f"cd {folder} && find . -type f ! -name '*-{MIRA}.md' ! -name MEMORY.md -exec sha256sum {{}} + | sort"
    before = both.shell(others).stdout
    end = both.does(kind="learn", chat=MIRA, name="Mira", since=0, until=1 << 50)
    assert end["why"] is None and end["changed"] is True
    had = json.loads(both.shell(f"cat {folder}/*-{MIRA}.md").stdout.partition("- HAD ")[2])
    assert {*had["tools"]} - {"DeferredToolPlaceholder"} == {"StructuredOutput"} and "WORD-CHAT" in had["knows"]
    assert not {"MARK-VOICE", "MARK-FACTS", "MARK-NOTE"} & {*had["knows"]}
    assert before and both.shell(others).stdout == before
    assert f"-{MIRA}.md" in both.shell(f"cat {folder}/MEMORY.md").stdout


def test_a_side_session_sees_a_still_sticker_and_one_that_moves(both: Both) -> None:
    moves = both.shell(MOVES).stdout
    assert moves
    stickers = {1: base64.b64encode(photo("HI")).decode(), 2: moves}
    end = both.does(stickers, kind="look_at_stickers", emojis={1: "😂", 2: "🎉"})
    assert end["why"] is None and end["shows"] == {"1": "image/png", "2": "image/jpeg image/jpeg image/jpeg"}
