"""The conversation with the real engine: what goes on after a restart, and what a tap changes. See `both.py`."""

import json
from typing import Any

from raven.cards.from_agent import SHOWN
from raven.conversation.conversation import FRESH
from tests.raven.container.both import MIRA, OF_CLAUDE, Both
from tests.raven.container.inside_agent_api import to_try
from tests.raven.container.run import docker
from tests.raven.world import until

Json = dict[str, Any]


def test_claude_reads_the_messages_and_who_they_are_from(both: Both) -> None:
    index = both.tries("Read", file_path="/chats/index.json")
    assert "Mira" in index and str(MIRA) in index
    assert "WORD-CHAT see you at the lake" in both.tries("Read", file_path=f"/chats/{MIRA}.jsonl")


def test_claude_shows_a_card_and_hears_what_became_of_it(both: Both) -> None:
    version = json.loads(both.shell(f"tail -n 1 /chats/{MIRA}.jsonl").stdout)["version"]
    card = {"chat": MIRA, "version": version, "shows": "draft", "parts": [{"text": "WORD-CARD"}]}
    shown, answer = both.bot(("types", to_try("mcp__raven__card", card)), ("waits", 2))
    assert shown.endswith("Draft for Mira\n\nWORD-CARD") and SHOWN in answer
    assert "it is too long" in both.tries("mcp__raven__card", **{**card, "parts": [{"text": "x" * 3000}]})


def test_an_answer_is_one_trace_with_its_own_steps_and_cost(both: Both) -> None:
    both.bot(("types", "/clear"), ("waits", 1))
    both.tries("Read", file_path=f"/chats/{MIRA}.jsonl")
    [first] = both.traces
    assert [each["name"] for each in first["steps"]] == ["Claude", "Read", "Claude"]
    read = first["steps"][1]
    assert "WORD-CHAT" in str(read["result"]) and first["began"] < read["began"] < read["ended"] < first["ended"]
    assert len(first["chats"]) == 1 and first["chats"] != ["all"]
    both.types("WORD-SHORT")
    [second] = both.traces
    assert [each["name"] for each in second["steps"]] == ["Claude"]
    assert second["tokens"]["output_tokens"] == 10 < first["tokens"]["output_tokens"]  # As the made-up API says it.
    assert 0 < second["cost"] < first["cost"] and second["session"] == first["session"]


def test_the_words_reach_claude_as_they_are_and_attach_no_file(both: Both) -> None:
    said = both.types("@/app/.env /compact WORD-SLASH")
    assert said["words"].endswith("\n@/app/.env /compact WORD-SLASH")
    assert said["has_a_secret"] is False and said["appended"] is True
    paid = [each for each in docker("logs", f"{both.name}-api").stdout.splitlines() if "paid_with" in each]
    assert json.loads(paid[-1]) == {"paid_with": {"authorization": f"Bearer {OF_CLAUDE}"}}


def test_the_conversation_goes_on_after_a_restart_of_each_one_and_new_ends_it(both: Both) -> None:
    both.bot(("types", "/clear"), ("waits", 1))
    assert both.types("WORD-ONE")["knows"] == ["WORD-ONE"]
    assert docker("restart", both.agent).returncode == 0
    assert both.types("WORD-TWO")["knows"] == ["WORD-ONE", "WORD-TWO"]
    assert docker("restart", both.name).returncode == 0
    assert both.types("WORD-THREE")["knows"] == ["WORD-ONE", "WORD-TWO", "WORD-THREE"]
    both.tries("mcp__raven__card", chat="WORD-ONE")  # The engine notes a call with a wrong field beside the session.
    assert both.shell("find /raven -name 'mcp-logs-*'").stdout
    look = "grep -rlE 'WORD-(ONE|TWO|THREE)' /raven"
    assert both.shell(look).stdout
    assert both.bot(("types", "/clear"), ("waits", 1)) == [f"{FRESH} 1 chat still waits: /inbox"]
    assert both.shell(look).stdout == ""  # Not one file of the volume has a word of it.
    assert both.types("WORD-FOUR")["knows"] == ["WORD-FOUR"]


def test_claude_has_the_voice_the_facts_and_the_index_and_can_change_its_memory(both: Both) -> None:
    both.bot(("types", "/clear"), ("waits", 1))
    assert sorted(both.types("hello")["marks"]) == ["MARK-FACTS", "MARK-VOICE"]
    folder = "/raven/work/memory"
    both.tries("Write", file_path=f"{folder}/mira-{MIRA}.md", content="- MARK-MIRA")
    both.tries("Bash", command=f"echo '- MARK-INDEX' >> {folder}/MEMORY.md")
    both.bot(("types", "/clear"), ("waits", 1))
    # The engine always loads the index, and the file of a person only when Claude opens it.
    assert sorted(both.types("hello")["marks"]) == ["MARK-FACTS", "MARK-INDEX", "MARK-VOICE"]
    [page] = both.bot(("types", "/memory"), ("waits", 1))
    assert page.startswith("Memory\n")
    assert "MARK-MIRA" in both.shell(f"cat {folder}/mira-{MIRA}.md").stdout
    assert docker("restart", both.agent).returncode == 0  # It looks for the copy of the night at each start.
    until(lambda: both.shell("ls -d /raven/memory-of-*").returncode == 0)
    assert both.shell("cat /raven/memory-of-*/voice.md").stdout.endswith("MARK-VOICE\n")


def test_a_stop_of_either_one_in_the_middle_of_an_answer_loses_nothing(both: Both) -> None:
    assert both.bot(("types", "SLOWLY WORD-FIVE"), ("leaves", 3)) == []  # The bot is gone before the answer.
    [answer] = both.bot(("waits", 1))
    assert "WORD-FIVE" in json.loads(answer)["knows"]
    assert both.bot(("types", "SLOWLY WORD-SIX"), ("leaves", 3)) == []
    assert docker("restart", "--time", "0", both.agent).returncode == 0
    [answer] = both.bot(("waits", 1))
    assert "WORD-SIX" in json.loads(answer)["knows"]
    assert both.bot(("leaves", 3)) == []  # And no second answer.


def test_the_stop_button_ends_an_answer_and_the_conversation_goes_on(both: Both) -> None:
    assert both.bot(("types", "SLOWLY WORD-SEVEN"), ("stops",), ("leaves", 10)) == []  # It had no word yet.
    assert "WORD-EIGHT" in both.types("WORD-EIGHT")["knows"]


def test_a_question_of_claude_gets_the_tap_of_the_owner_and_after_a_restart_it_comes_again(both: Both) -> None:
    choices = [{"label": each, "description": "made up"} for each in ("From work", "Your cousin")]
    question = {"question": "Which Ben?", "header": "Ben", "options": choices, "multiSelect": False}
    ask = ("types", f"TRY {json.dumps(['AskUserQuestion', {'questions': [question]}])}")
    closed, answer = both.bot(ask, ("waits", 1), ("taps", "Your cousin"), ("waits", 2))
    assert closed == "Which Ben?\nYour answer: Your cousin" and "Your cousin" in answer
    assert len(both.bot(ask, ("waits", 1))) == 1
    assert docker("restart", "--time", "0", both.agent).returncode == 0
    [new, answer] = both.bot(("waits", 1), ("taps", "From work"), ("waits", 2))
    assert new == "Which Ben?\nYour answer: From work" and "From work" in answer
