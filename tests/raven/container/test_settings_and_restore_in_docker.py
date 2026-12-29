"""What outlasts new containers, an update and a restore: the settings, the skills of the owner, and all that a backup has. With the
real engine, see `both.py`."""

from pathlib import Path
from typing import Any

from tests.conftest import Build
from tests.raven.container.both import OUR_SKILLS, Both
from tests.raven_import.container.test_backup_in_docker import PASSWORD, Host

Json = dict[str, Any]


def test_a_change_in_the_settings_counts_from_the_next_words_and_after_a_restart(both: Both) -> None:
    both.bot(("types", "/clear"), ("waits", 1))
    first = both.types("WORD-BEFORE")
    assert (first["model"], first["effort"]) == ("claude-opus-5-6", "low")
    settings = ("types", "/settings"), ("waits", 1)
    [page] = both.bot(*settings, ("taps", "Sonnet"), ("taps", "high"))
    assert "Model: Sonnet, high effort." in page
    both.bot(*settings, ("taps", "What I can use"), ("taps", "Run commands and code"))
    for _ in range(2):
        said = both.types("WORD-AFTER")
        assert (said["model"], said["effort"]) == ("claude-sonnet-5-6", "high") and "WORD-BEFORE" in said["knows"]
        assert "No such tool" in both.tries("Bash", command="echo WORD-RAN")
        both.restart_agent()
    both.bot(*settings, ("taps", "What I can use"), ("taps", "Run commands and code"))
    assert "WORD-RAN" in both.tries("Bash", command="echo WORD-RAN")


def test_a_skill_of_the_owner_is_there_at_once_and_after_an_update(both: Both) -> None:
    both.bot(("types", "/clear"), ("waits", 1))
    assert {*both.types("WORD-BEFORE")["skills"]} == {*OUR_SKILLS}
    folder = "/raven/work/.claude/skills"
    text = "---\\nname: trips\\ndescription: Plans a trip.\\n---\\nWORD-TRIP\\n"
    assert both.shell(f"mkdir {folder}/trips && printf -- '{text}' > {folder}/trips/SKILL.md").returncode == 0
    # Ours are in the image, and nothing there can change them.
    assert both.shell(f"echo x >> {folder}/drafting/SKILL.md").returncode != 0
    for _ in range(2):
        assert "trips" in both.types("WORD-AFTER")["skills"]
        [page] = both.bot(("types", "/settings"), ("waits", 1), ("taps", "My skills"))
        assert "trips (made for you)\nPlans a trip." in page
        assert "Launching skill: trips" in both.tries("Skill", skill="trips")
        both.start()  # New containers, as after an update.
    both.bot(("types", "/settings"), ("waits", 1), ("taps", "My skills"), ("taps", "trips: on"))
    assert "allowlist" in both.tries("Skill", skill="trips")


def test_a_restore_brings_the_conversation_the_memory_and_the_skills_back(
    both: Both, build: Build, tmp_path: Path
) -> None:
    """With the real script, over an agent that has gone on since the backup."""
    host = Host(tmp_path, build("import"), both.name)
    (host.project / ".env").write_text("RAVEN_TELEGRAM_TOKEN=PRIVATE\n")
    skills, notes = "/raven/work/.claude/skills", "/raven/work/memory/notes.md"

    def keeps(name: str) -> None:
        text = f"---\\nname: {name}\\ndescription: Made up.\\n---\\nPRIVATE\\n"
        command = f"mkdir {skills}/{name} && printf -- '{text}' > {skills}/{name}/SKILL.md && echo {name} > {notes}"
        assert both.shell(command).returncode == 0

    both.bot(("types", "/clear"), ("waits", 1))
    both.types("WORD-KEPT")
    keeps("kept")
    host.run("backup", typed=PASSWORD * 2)
    [backup] = host.project.glob("raven-backup-*")
    assert "WORD-KEPT" in both.types("WORD-LATER")["knows"]  # Both go on after it.
    keeps("made-after-it")

    both.compose("rm", "--stop", "--force", "bot", "agent")
    host.run("restore", str(backup), typed=f"{PASSWORD}yes\n")
    both.start()
    answer = both.types("WORD-NEXT")
    assert answer["knows"] == ["WORD-KEPT", "WORD-NEXT"]
    assert "kept" in answer["skills"] and "made-after-it" not in answer["skills"]
    assert both.shell(f"cat {notes}").stdout == "kept\n"
    assert both.shell("grep -rlE 'WORD-LATER|made-after-it' /raven/work /raven/config /raven/jobs").stdout == ""
