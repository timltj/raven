"""`.env.sample` and the table in `docs/getting-started.md` are the settings in `raven/settings.py`.

After a change there, write both again: uv run python -m tests.raven.test_settings_table
"""

import shutil
import subprocess
from pathlib import Path

import pytest

from raven.settings import SETTINGS, Setting, settings_from
from tests.raven.harness import made_up_settings

ROOT = Path(__file__).parents[2]
README, SAMPLE = ROOT / "docs/getting-started.md", ROOT / ".env.sample"
BEGIN, END = "<!-- settings: made from settings.py -->\n", "<!-- end of the settings -->"
HEAD = """\
# All settings of the bot. Copy this file, and close the copy to other accounts:
#
#   cp .env.sample .env
#   chmod 600 .env
#
# Then fill in the copy. Git ignores it, and it must never go anywhere. A change counts from the next start:
# ./raven start

# --- What it needs ---
"""
OTHERS = """
# --- What you can change ---
#
# Each line has its default. To change one, delete the "#" before its name.
"""
BY_NAME = {each.short: each for each in SETTINGS}


def sample() -> str:
    def entry(setting: Setting) -> str:
        same = f" Only in place of {BY_NAME[setting.instead_of].name}." if setting.instead_of else ""
        line = f"{setting.name}=" if setting.is_needed else f"#{setting.name}={setting.default}"
        return f"\n# {setting.meaning}{same} Allowed: {setting.values.allowed}.\n{line}\n"

    needed = [each for each in SETTINGS if each.is_needed or each.instead_of]
    return "".join([HEAD, *map(entry, needed), OTHERS, *(entry(each) for each in SETTINGS if each not in needed)])


def table() -> str:
    def row(setting: Setting) -> str:
        there = "none" if setting.can_be_empty else f"`{setting.default}`"
        there = f"in place of `{BY_NAME[setting.instead_of].name}`" if setting.instead_of else there
        allowed = setting.values.allowed
        return (
            f"| `{setting.name}` | {'needed' if setting.is_needed else there} | {setting.meaning} "
            f"{allowed[0].upper()}{allowed[1:]}. |\n"
        )

    return "".join(
        ["| Setting | Default | What it does, and what it can be |\n", "|---|---|---|\n", *map(row, SETTINGS)]
    )


def test_the_sample_and_the_readme_have_every_setting_as_it_is_in_the_code() -> None:
    there, end, _ = README.read_text(encoding="utf-8").partition(BEGIN)[2].partition(END)
    assert end and there == table(), "Run the command at the top of this file."
    assert SAMPLE.read_text(encoding="utf-8") == sample(), "Run the command at the top of this file."


def test_the_sample_has_no_value_for_what_only_the_owner_knows() -> None:
    lines = [line for line in SAMPLE.read_text(encoding="utf-8").splitlines() if line and not line.startswith("#")]
    names = ["TELEGRAM_TOKEN", "CLAUDE_API_KEY", "NAME", "PRONOUNS", "TIME_ZONE"]
    assert lines == [f"RAVEN_{name}=" for name in names]


def test_the_lines_of_the_sample_change_nothing_if_someone_uses_all_of_them() -> None:
    text = SAMPLE.read_text(encoding="utf-8").replace("#RAVEN_", "RAVEN_")
    for name, value in (
        ("TELEGRAM_TOKEN", "12:MADE-UP"),
        ("CLAUDE_TOKEN", "MADE-UP-TOO"),
        ("NAME", "Theo"),
        ("PRONOUNS", "he/him"),
        ("TIME_ZONE", "Australia/Perth"),
    ):
        text = text.replace(f"RAVEN_{name}=\n", f"RAVEN_{name}={value}\n")
    assert settings_from(text) == made_up_settings()


def test_git_takes_what_is_made_up_and_never_what_is_the_owners(tmp_path: Path) -> None:
    subprocess.run(["git", "init", "-q", tmp_path], check=True)
    shutil.copy(ROOT / ".gitignore", tmp_path)
    (tmp_path / "me").mkdir()
    names = [
        ".env",
        ".env.bot",
        ".env.proxy",
        ".env.proxy.yaml",
        ".env.proxy.new",
        ".env.local",
        ".env.sample.bak",
        "me/voice.md",
        "me/facts.md",
        "CLAUDE.local.md",
        "notes/a.md",
    ]
    made_up = [".env.sample", "examples/voice.md", "examples/facts.md"]
    ignored = subprocess.run(
        ["git", "-C", tmp_path, "check-ignore", *names, *made_up], capture_output=True, text=True, check=False
    ).stdout.split()
    assert ignored == names


def test_git_has_no_file_that_it_ignores() -> None:
    """A file that was there before its line in `.gitignore` stays in Git, and goes up with the next push."""
    if not (ROOT / ".git").exists():
        pytest.skip("this copy has no Git")
    found = subprocess.run(
        ["git", "-C", ROOT, "ls-files", "--cached", "--ignored", "--exclude-per-directory=.gitignore"],
        capture_output=True,
        text=True,
        check=True,
    )
    assert found.stdout.splitlines() == []


if __name__ == "__main__":
    SAMPLE.write_text(sample(), encoding="utf-8")
    start, _, rest = README.read_text(encoding="utf-8").partition(BEGIN)
    README.write_text(start + BEGIN + table() + END + rest.partition(END)[2], encoding="utf-8")
