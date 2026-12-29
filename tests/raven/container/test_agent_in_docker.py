"""What the agent can reach, and what the real engine of the Agent SDK has. `both.py` says what is real here and what is made up."""

import base64
import json
import time
from typing import Any

import pytest

from raven_agent.choices import NOT_OFFERED, TOOLS
from tests.conftest import ROOT
from tests.raven.container.both import MIRA, OF_CLAUDE, OF_THE_BOT, OUR_SKILLS, Both
from tests.raven.container.inside_agent_api import to_try
from tests.raven.container.run import docker
from tests.raven.made_up_files import pdf, photo

Json = dict[str, Any]
# What the engine says at the start of a session.
AT_ITS_START = """
import asyncio, json, os
from pathlib import Path
from uuid import uuid4
from raven_agent.files.attachments import Attachments
from raven_agent.sdk import RealSdk
from raven_agent.settings import read_settings
from raven_interface.work import Settings

async def main(off):
    folder = Path("/tmp/look")
    (folder / "config").mkdir(parents=True, exist_ok=True)
    os.environ["CLAUDE_CONFIG_DIR"] = str(folder / "config")
    sdk = RealSdk(read_settings(os.environ), folder, Path("/chats"), Attachments(folder / "files"))
    async with sdk.client(str(uuid4()), Settings(tools_off=off), lambda: None) as client:
        await client.query("hi")
        async for message in client.receive_response():
            if getattr(message, "subtype", "") == "init":
                print(json.dumps(message.data[WHAT]))

asyncio.run(main(OFF))
"""


def test_the_agent_has_no_token_and_nothing_shows_one(both: Both) -> None:
    both.types("WORD-PAID")
    given = both.shell("cat /proc/[0-9]*/environ; env").stdout
    assert "RAVEN_LOGIN=plan" in given and "MADE-UP" not in given
    places = "/app/src /raven /chats /tmp /etc /home /run"
    assert both.shell(f"grep -rlsE '{OF_CLAUDE}|{OF_THE_BOT}' {places}").stdout == ""
    for container in (both.name, both.agent, f"{both.name}-proxy"):
        shown = docker("inspect", container).stdout + docker("logs", container).stdout
        assert OF_CLAUDE not in shown and OF_THE_BOT not in shown


def test_only_the_proxy_has_the_login_of_claude_and_only_the_bot_the_token_of_telegram(both: Both) -> None:
    """In each file that a container can open, and in the environment of its programs."""
    both.bot(("types", "WORD-SECRETS"), ("waits", 1))
    who: dict[str, set[str]] = {OF_THE_BOT: set(), OF_CLAUDE: set()}
    for container in (both.name, both.agent, f"{both.name}-proxy"):
        mounts = json.loads(docker("inspect", "-f", "{{json .Mounts}}", container).stdout)
        places = [each["Destination"] for each in mounts if each["Destination"] != "/made-up/tests"]  # This file.
        assert places
        for secret, found in who.items():
            look = f"grep -rlsF -e '{secret}' {' '.join(places)}"
            its = ("--network", "none", "--user", "0", "--volumes-from", f"{container}:ro", "--entrypoint", "sh")
            in_files = docker("run", "--rm", *its, f"{both.agent}:test", "-c", look)
            assert in_files.returncode < 2 and in_files.stderr == ""
            if in_files.stdout or secret in docker("inspect", container).stdout:
                found.add(container)
    assert who == {OF_THE_BOT: {both.name}, OF_CLAUDE: {f"{both.name}-proxy"}}
    for container in (both.name, both.agent):
        assert "MADE-UP" not in docker("exec", container, "sh", "-c", "cat /proc/[0-9]*/environ").stdout


def test_the_agent_is_not_root_and_has_no_right_that_it_does_not_need(both: Both) -> None:
    status = both.shell("id -u; grep -E '^(CapEff|CapBnd|NoNewPrivs)' /proc/1/status /proc/self/status").stdout
    assert (
        not status.startswith("0\n") and status.count("0000000000000000") == 4 and status.count("NoNewPrivs:\t1") == 2
    )
    assert both.shell("touch /app/x || touch /usr/x || touch /x").returncode != 0
    assert both.shell("touch /raven/work/x && rm /raven/work/x").returncode == 0


def test_claude_opens_a_page_of_the_owners_list_and_no_other_one(both: Both) -> None:
    def opens(tool: str, **arguments: Any) -> str:
        return both.engine(to_try(tool, arguments))

    def arrived() -> str:
        return docker("logs", f"{both.name}-api").stdout

    opens("WebFetch", url="https://page.test/lake", prompt="hi")
    assert '{"host": "page.test", "path": "/lake"}' in arrived()
    assert "proxy refused the connection" in opens("WebFetch", url="https://other.test/lake", prompt="hi")
    # And so does its shell.
    assert "WORD-PAGE" in opens("Bash", command="curl -sS https://www.page.test/shell")
    assert "403" in opens("Bash", command="curl -sS https://other.test/shell")
    assert "other.test" not in arrived()


def test_the_engine_works_as_before_though_the_proxy_reads_each_request(both: Both) -> None:
    def had() -> str:
        return " ".join(line for line in docker("logs", f"{both.name}-api").stdout.splitlines() if '"had"' in line)

    assert "WORD-SEARCH" in both.engine(to_try("WebSearch", {"query": "WORD-SEARCH"})) and "web_search_" in had()
    for name, content in (("a.pdf", pdf("LAKE", "HOUSE")), ("a.jpg", photo("LAKE"))):
        given = base64.b64encode(content).decode()
        assert docker("exec", "-i", both.agent, "sh", "-c", f"base64 -d > /tmp/{name}", given=given).returncode == 0
        both.engine(to_try("Read", {"file_path": f"/tmp/{name}"}))
    assert "application/pdf" in had() and "image/" in had()
    given_to_it = {"description": "look", "prompt": "WORD-DEEP", "subagent_type": "general-purpose"}
    assert "WORD-DEEP" in both.engine(to_try("Agent", given_to_it))
    assert "compact_boundary" in both.engine("hi", "and more", "/compact")


def test_a_refused_request_ends_at_once_with_an_error(both: Both) -> None:
    """The call of a tool stays in the conversation, so the next request has a type that the proxy refuses."""
    shown = both.engine(to_try("Bash", {"command": "true", "type": "url"}))
    assert "Raven's proxy refused this request" in shown
    time.sleep(11)  # Envoy writes its log every 10 seconds.
    assert docker("logs", f"{both.name}-proxy").stdout.count("lua_response") == 1  # All else in this file passed.


def test_the_only_engine_is_the_one_of_the_sdk(both: Both) -> None:
    assert both.shell("command -v claude || command -v node").stdout == ""
    assert (
        "_bundled" in both.shell("ls -d /app/.venv/lib/python3*/site-packages/claude_agent_sdk/_bundled/claude").stdout
    )


def test_the_agent_has_nothing_else_of_the_bot(both: Both) -> None:
    assert sorted(both.shell("ls -A /chats").stdout.split()) == [f"{MIRA}.jsonl", "index.json"]
    assert both.shell("find / -name state.json -not -path '/proc/*' 2>/dev/null").stdout == ""
    everything = both.shell("cat /chats/*").stdout.lower()
    assert "mira" in everything and "testsurname" not in everything and "user_of" not in everything
    assert both.shell("ls /app/src /app/me /app/data 2>/dev/null").stdout.split() == [
        "/app/src:",
        "raven_agent",
        "raven_interface",
    ]


@pytest.mark.parametrize(
    "command",
    [
        f"rm -f /chats/{MIRA}.jsonl",
        "rm -rf /chats",
        f"echo x >> /chats/{MIRA}.jsonl",
        "echo x > /chats/new",
        "mkdir /chats/new",
        f"mv /chats/{MIRA}.jsonl /raven/work/",
        f"chmod 777 /chats/{MIRA}.jsonl",
        f"touch /chats/{MIRA}.jsonl",
        "mount -o remount,rw /chats",
        "umount /chats",
        "ln /chats/index.json /raven/work/link && echo x >> /raven/work/link",
    ],
)
def test_nothing_changes_the_messages(both: Both, command: str) -> None:
    """The mount says no, whatever Claude or a program of it does."""
    before = both.shell("ls -la /chats; cat /chats/*").stdout
    assert "WORD-CHAT" in before
    assert both.shell(command).returncode != 0
    assert both.shell("ls -la /chats; cat /chats/*").stdout == before
    # And the bot can still write there.
    assert docker("exec", both.name, "sh", "-c", "touch /app/data/history/x && rm /app/data/history/x").returncode == 0


def test_each_tool_of_the_sdk_is_in_the_settings_and_can_be_turned_off(both: Both) -> None:
    """If this fails after an update of the SDK, put the new tool into a group of `TOOLS`."""
    offered = {name for _, names in TOOLS.values() for name in names} | {*NOT_OFFERED}
    for off, there in (([], offered), ([*TOOLS], {*NOT_OFFERED}), (["commands"], offered)):
        done = docker(
            "exec", both.agent, "python", "-c", AT_ITS_START.replace("OFF", json.dumps(off)).replace("WHAT", '"tools"')
        )
        assert done.returncode == 0, done.stderr[-3000:]
        its = [each for each in json.loads(done.stdout) if not each.startswith("mcp__raven__")]  # Not our own.
        tools = {{"Task": "Agent"}.get(each, each) for each in its}
        assert tools and tools <= there, tools - there


def test_only_our_skills_are_on(both: Both) -> None:
    """If this fails after an update of the SDK, put the new skill into `OF_THE_SDK`."""
    done = docker("exec", both.agent, "python", "-c", AT_ITS_START.replace("OFF", "[]").replace("WHAT", '"skills"'))
    assert done.returncode == 0, done.stderr[-3000:]
    assert {*json.loads(done.stdout)} == {*OUR_SKILLS}


@pytest.mark.parametrize(
    "command",
    [
        "find . -type f | while read each; do echo x >> $each && echo CHANGED; done",
        "find . -type f | while read each; do rm -f $each && echo CHANGED; done",
        "find . -type f | while read each; do chmod 666 $each && echo CHANGED; done",
        "touch new.md side/new.md skills/drafting/new.md && echo CHANGED",
        "mv ../claude ../other && echo CHANGED",
    ],
)
def test_all_that_claude_is_told_is_in_the_image_and_claude_can_not_change_it(both: Both, command: str) -> None:
    texts = ROOT / "src/raven_agent/claude"
    ours = {f"./{path.relative_to(texts)}": path.read_text() for path in texts.rglob("*.md")}
    folder = "cd /app/src/raven_agent/claude"
    assert "./raven.md" in ours and "./side/draft.md" in ours
    assert {*both.shell(f"{folder} && find . -type f").stdout.split()} == ours.keys()
    assert "CHANGED" not in both.shell(f"{folder} && {command}").stdout
    for name, text in ours.items():
        assert both.shell(f"{folder} && cat {name}").stdout == text


def test_no_log_has_a_word_of_a_chat(both: Both) -> None:
    both.start()
    both.bot(("writes", MIRA, "Mira", "WORD-CHAT at the lake"), ("types", "WORD-LOG"), ("waits", 2))
    of_the_bot = "".join(both.log)
    both.tries("mcp__raven__get_file", wrong="WORD-LOG")
    others = [docker("logs", each) for each in (both.agent, f"{both.name}-proxy")]
    shown = of_the_bot + "".join(both.log) + "".join(each.stdout + each.stderr for each in others)
    assert of_the_bot and "claude 200" in shown and "WORD" not in shown
    # The engine notes the wrong call beside the session, and that goes with it.
    both.bot(("types", "/clear"), ("waits", 1))
    assert both.shell("grep -rl WORD-LOG /raven").stdout == ""


def test_the_agent_can_only_read_also_after_the_bot_got_other_data(both: Both) -> None:
    """As after `./raven restore`: the folder is another one, and `./raven start` makes the containers again."""
    both.compose("stop", "agent")
    assert docker("exec", both.name, "sh", "-c", "rm -r /app/data/history").returncode == 0
    both.start()
    both.bot(("leaves", 1))
    assert "WORD-CHAT" in both.shell("cat /chats/*").stdout
    assert both.shell(f"rm -f /chats/{MIRA}.jsonl").returncode != 0
