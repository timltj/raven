"""What the agent can reach and change, and what the real engine of the Agent SDK does with it. `stack.py` says what is real here and
what is made up."""

import base64
import json
from pathlib import Path
from typing import Any

from raven.cards.agent_cards import SHOWN
from raven.conversation.conversation import FRESH
from raven_agent.preferences import NOT_OFFERED, TOOLS
from tests.raven.container.inside_agent_api import to_try
from tests.raven.container.moves import PASSWORD, Host
from tests.raven.container.run import docker
from tests.raven.container.stack import MIRA, OF_CLAUDE, OF_THE_BOT, OUR_SKILLS, Stack
from tests.raven.sample_files import pdf, photo

Json = dict[str, Any]
# What the engine says at the start of a session.
AT_ITS_START = """
import asyncio, json, os, sys
from pathlib import Path
from uuid import uuid4
from raven_agent.storage.attachments import Attachments
from raven_agent.sdk import RealSdk
from raven_interface.settings import agent_settings
from raven_interface.work import Settings

async def main():
    folder = Path("/tmp/look")
    (folder / "config").mkdir(parents=True, exist_ok=True)
    os.environ["CLAUDE_CONFIG_DIR"] = str(folder / "config")
    sdk = RealSdk(agent_settings(), folder, Path("/chats"), Attachments(folder / "files"))
    async with sdk.client(str(uuid4()), Settings(tools_off=json.loads(sys.argv[1])), lambda: None) as client:
        await client.query("hi")
        async for message in client.receive_response():
            if getattr(message, "subtype", "") == "init":
                print(json.dumps([message.data["tools"], message.data["skills"]]))

asyncio.run(main())
"""


def test_only_the_proxy_has_the_login_of_claude_and_only_the_bot_the_token_of_telegram(stack: Stack) -> None:
    """In each file that a container can open, in the environment of its programs, and in what Docker shows."""
    who: dict[str, set[str]] = {OF_THE_BOT: set(), OF_CLAUDE: set()}
    for container in (stack.name, stack.agent, f"{stack.name}-proxy"):
        mounts = json.loads(docker("inspect", "-f", "{{json .Mounts}}", container).stdout)
        places = [each["Destination"] for each in mounts if each["Destination"] != "/made-up/tests"]  # This file.
        assert places
        for secret, found in who.items():
            look = f"grep -rlsF -e '{secret}' {' '.join(places)}"
            its = ("--network", "none", "--user", "0", "--volumes-from", f"{container}:ro", "--entrypoint", "sh")
            in_files = docker("run", "--rm", *its, f"{stack.agent}:local", "-c", look)
            assert in_files.returncode < 2 and in_files.stderr == ""
            if in_files.stdout:
                found.add(container)
        shown = docker("inspect", container).stdout + docker("logs", container).stdout
        assert shown and OF_CLAUDE not in shown and OF_THE_BOT not in shown
    assert who == {OF_THE_BOT: {stack.name}, OF_CLAUDE: {f"{stack.name}-proxy"}}
    given = stack.shell("cat /proc/[0-9]*/environ; env").stdout
    assert "PATH=" in given and "RAVEN_" not in given and "MADE-UP" not in given
    # And in what is in no volume.
    assert stack.shell(f"grep -rlsE '{OF_CLAUDE}|{OF_THE_BOT}' /app/src /tmp /etc /home /run").stdout == ""


def test_claude_reads_the_messages_and_nothing_changes_them_or_what_it_is_told(stack: Stack) -> None:
    """Linux says no, whatever Claude or a program of it does."""
    messages, told = f"/chats/{MIRA}.jsonl", "/app/src/raven_agent/claude/raven.md"
    look = f"ls -la /chats; cat /chats/* {told}"
    before = stack.shell(look).stdout
    assert "WORD-CHAT" in before
    for command in (
        f"rm -f {messages}",
        f"echo x >> {messages}",
        "echo x > /chats/new",
        "mount -o remount,rw /chats",
        f"echo x >> {told}",
        "echo x >> /raven/work/.claude/skills/drafting/SKILL.md",
    ):
        assert stack.shell(command).returncode != 0, command
    assert stack.shell(look).stdout == before


def test_each_tool_and_skill_of_the_sdk_is_known_and_a_tool_can_be_turned_off(stack: Stack) -> None:
    """If this fails after an update of the SDK, put a new tool into a group of `TOOLS`, and a new skill into `OF_THE_SDK`."""
    offered = {name for _, names in TOOLS.values() for name in names} | {*NOT_OFFERED}
    for off, there in (([], offered), ([*TOOLS], {*NOT_OFFERED})):
        done = docker("exec", stack.agent, "python", "-c", AT_ITS_START, json.dumps(off))
        assert done.returncode == 0, done.stderr[-3000:]
        its, skills = json.loads(done.stdout)
        tools = {{"Task": "Agent"}.get(each, each) for each in its if not each.startswith("mcp__raven__")}
        assert tools and tools <= there, tools - there
        assert {*skills} == {*OUR_SKILLS}


def test_the_engine_works_through_the_proxy_and_gets_only_a_page_of_the_owners_list(stack: Stack) -> None:
    for name, content in (("a.pdf", pdf("LAKE", "HOUSE")), ("a.jpg", photo("LAKE"))):
        given = base64.b64encode(content).decode()
        assert docker("exec", "-i", stack.agent, "sh", "-c", f"base64 -d > /tmp/{name}", given=given).returncode == 0
    said = stack.engine(
        to_try("WebSearch", {"query": "WORD-SEARCH"}),
        to_try("Read", {"file_path": "/tmp/a.pdf"}),
        to_try("Read", {"file_path": "/tmp/a.jpg"}),
        to_try("Agent", {"description": "look", "prompt": "WORD-DEEP", "subagent_type": "general-purpose"}),
        to_try("WebFetch", {"url": "https://page.test/lake", "prompt": "hi"}),
        to_try("WebFetch", {"url": "https://other.test/lake", "prompt": "hi"}),
        to_try("Bash", {"command": "curl -sS https://other.test/shell"}),
        "/compact",
        # The call of a tool stays in the conversation, so the next request has a type that the proxy refuses.
        to_try("Bash", {"command": "true", "type": "url"}),
    )
    before, compacted, after = said.partition("compact_boundary")
    assert compacted and "WORD-SEARCH" in before and "WORD-DEEP" in before
    assert "proxy refused the connection" in before and "response 403" in before  # The page, and its shell.
    assert "Raven's proxy refused this request" not in before and "Raven's proxy refused this request" in after
    arrived = docker("logs", f"{stack.name}-api").stdout
    assert '{"host": "page.test", "path": "/lake"}' in arrived and "other.test" not in arrived
    assert all(each in arrived for each in ("web_search_", "application/pdf", "image/"))


def test_a_crash_in_the_middle_of_an_answer_loses_nothing_and_clear_deletes_all_of_it(stack: Stack) -> None:
    _, first = stack.bot(("types", "/clear"), ("waits", 1), ("types", "WORD-ONE"), ("waits", 2))
    assert json.loads(first)["knows"] == ["WORD-ONE"]
    assert stack.bot(("types", "SLOWLY WORD-TWO"), ("leaves", 3)) == []  # The bot is gone before the answer.
    assert docker("restart", "--time", "0", stack.agent).returncode == 0
    [answer] = stack.bot(("waits", 1))
    assert json.loads(answer)["knows"] == ["WORD-ONE", "WORD-TWO"]
    stack.tries("mcp__raven__get_file", chat="WORD-ONE", number=1)
    look = "grep -rlE 'WORD-(ONE|TWO)' /raven"
    assert "/mcp-logs-" in stack.shell(look).stdout  # The engine notes a call with a wrong field beside the session.
    [fresh] = stack.bot(("types", "/clear"), ("waits", 1))
    assert fresh.startswith(FRESH) and stack.shell(look).stdout == ""  # Not one file of the volume has a word of it.


def test_what_the_owner_types_is_only_text(stack: Stack) -> None:
    words = f"@/chats/{MIRA}.jsonl /compact WORD-SLASH"  # Else the engine would attach the file.
    _, answer = stack.bot(("types", "/clear"), ("waits", 1), ("types", words), ("waits", 2))
    said = json.loads(answer)
    assert said["words"].endswith(f"\n{words}") and said["knows"] == ["WORD-SLASH"]
    assert said["has_a_secret"] is False and said["appended"] is True


def test_a_card_and_a_question_of_claude_reach_the_owner(stack: Stack) -> None:
    version = json.loads(stack.shell(f"tail -n 1 /chats/{MIRA}.jsonl").stdout)["version"]
    card = {"chat": MIRA, "version": version, "shows": "draft", "parts": [{"text": "WORD-CARD"}]}
    choices = [{"label": each, "description": "made up"} for each in ("From work", "Your cousin")]
    question = {"question": "Which Ben?", "header": "Ben", "options": choices, "multiSelect": False}
    shown, heard, closed, answer = stack.bot(
        *(("types", to_try("mcp__raven__card", card)), ("waits", 2)),
        *(("types", to_try("AskUserQuestion", {"questions": [question]})), ("waits", 3)),
        *(("taps", "Your cousin"), ("waits", 4)),
    )
    assert shown.endswith("Draft for Mira\n\nWORD-CARD") and SHOWN in heard
    assert closed == "Which Ben?\nYour answer: Your cousin" and "Your cousin" in answer


def test_an_answer_is_one_trace_with_its_own_steps_and_cost(stack: Stack) -> None:
    reads = to_try("Read", {"file_path": f"/chats/{MIRA}.jsonl"})
    stack.bot(
        *(("types", "/clear"), ("waits", 1), ("types", reads), ("waits", 2)), ("types", "WORD-SHORT"), ("waits", 3)
    )
    first, second = stack.traces
    assert [each["name"] for each in first["steps"]] == ["Claude", "Read", "Claude"]
    read = first["steps"][1]
    assert "WORD-CHAT" in str(read["result"]) and first["began"] < read["began"] < read["ended"] < first["ended"]
    assert len(first["chats"]) == 1 and first["chats"] != ["all"]
    assert [each["name"] for each in second["steps"]] == ["Claude"]
    assert second["tokens"]["output_tokens"] == 10 < first["tokens"]["output_tokens"]  # As the made-up API says it.
    assert 0 < second["cost"] < first["cost"] and second["session"] == first["session"]


def test_claude_has_the_voice_the_facts_and_the_index_and_can_change_its_memory(stack: Stack) -> None:
    folder = "/raven/work/memory"
    stack.tries("Write", file_path=f"{folder}/mira-{MIRA}.md", content="- MARK-MIRA")
    assert "MARK-MIRA" in stack.shell(f"cat {folder}/mira-{MIRA}.md").stdout
    assert stack.shell(f"echo '- MARK-INDEX' >> {folder}/MEMORY.md").returncode == 0
    _, said = stack.bot(("types", "/clear"), ("waits", 1), ("types", "hello"), ("waits", 2))
    # The engine always loads the index, and the file of a person only when Claude opens it.
    assert sorted(json.loads(said)["marks"]) == ["MARK-FACTS", "MARK-INDEX", "MARK-VOICE"]


def test_no_log_has_a_word_of_a_chat(stack: Stack) -> None:
    """After all that the tests above did since the start."""
    others = [docker("logs", each) for each in (stack.agent, f"{stack.name}-proxy")]
    shown = "".join(stack.log) + "".join(each.stdout + each.stderr for each in others)
    assert stack.log and "claude 200" in shown and "WORD" not in shown


def test_a_backup_brings_all_of_it_to_another_computer(stack: Stack, tmp_path: Path) -> None:
    """With the real script, and new volumes. The bot and the agent go on after the backup. A stop leaves no copy of the settings,
    and a start after it works."""
    old, new = (Host(tmp_path / name, stack.name) for name in ("old", "new"))
    (old.project / ".env").write_text("RAVEN_TELEGRAM_TOKEN=PRIVATE\n")
    skill, note = "/raven/work/.claude/skills/trips", "/raven/work/memory/notes.md"
    text = "---\\nname: trips\\ndescription: Made up.\\n---\\nPRIVATE\\n"
    made = stack.shell(f"mkdir {skill} && printf -- '{text}' > {skill}/SKILL.md && echo WORD-NOTE > {note}")
    assert made.returncode == 0
    stack.bot(("types", "/clear"), ("waits", 1), ("types", "WORD-KEPT"), ("waits", 2))
    old.run("backup", typed=PASSWORD * 2)
    [backup] = old.project.glob("raven-backup-*")
    assert "WORD-KEPT" in stack.types("WORD-LATER")["knows"]

    stack.compose("rm", "--stop", "--force", "api")  # The script doesn't know it.
    old.run("stop", typed="")
    left = docker("volume", "ls", "-q", "--filter", f"name={stack.name}-").stdout.split()
    assert {*left} == {f"{stack.name}-data", f"{stack.name}-agent"}
    assert docker("volume", "rm", *left).returncode == 0
    new.run("restore", str(backup), typed=PASSWORD)
    assert (new.project / ".env").read_text() == "RAVEN_TELEGRAM_TOKEN=PRIVATE\n"
    stack.start()
    answer = stack.types("WORD-NEXT")
    assert answer["knows"] == ["WORD-KEPT", "WORD-NEXT"] and "trips" in answer["skills"]
    assert stack.shell(f"cat {note}").stdout == "WORD-NOTE\n"
    # The folder with the messages is a new one, and Claude can still only read it.
    assert "WORD-CHAT" in stack.shell("cat /chats/*").stdout
    assert stack.shell(f"rm -f /chats/{MIRA}.jsonl").returncode != 0
