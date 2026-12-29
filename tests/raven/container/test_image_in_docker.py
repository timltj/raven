"""The images: how the one of the bot checks the settings, and what they don't have."""

from pathlib import Path

from tests.conftest import ROOT, Build
from tests.raven.container.run import docker


def test_the_image_checks_the_settings_as_the_start_script_asks_it_to(build: Build, tmp_path: Path) -> None:
    image, env, sample = build("app"), tmp_path / ".env", (ROOT / ".env.sample").read_text()
    its = (("TELEGRAM_TOKEN", "12:MADE-UP"), ("API_KEY", "MADE-UP"), ("PRONOUNS", "she/her"), ("NAME", "Zoë"))
    for name, value in its:
        sample = sample.replace(f"{name}=\n", f"{name}={value}\n")
    (mine := tmp_path / "me").mkdir()
    for file in ("voice.md", "facts.md"):
        (mine / file).write_text("MADE-UP\n")
    # The first one is an older name, which the list that `.env.sample` links to has too. Debian alone doesn't know it.
    for zone, code, said in (("US/Pacific", 0, ""), ("Berlin", 1, "RAVEN_TIME_ZONE must be")):
        env.write_text(sample.replace("ZONE=\n", f"ZONE={zone}\n"))
        env.chmod(0o600)
        done = docker(
            *("run", "--rm", "--network", "none", "--read-only", "--cap-drop", "ALL", "-v", f"{env}:/app/.env:ro"),
            *("--tmpfs", "/tmp:mode=1777", "--tmpfs", "/app/data:mode=1777"),
            *("-v", f"{mine}:/app/me:ro", image, "raven", "check"),
        )
        assert done.returncode == code and "MADE-UP" not in done.stdout + done.stderr
        assert said in done.stderr if said else done.stderr == ""


def test_each_image_has_only_what_its_part_needs(build: Build) -> None:
    """The bot runs no Claude and opens no attachment. And Claude in the agent would read a `CLAUDE.md` there as its own."""
    look = """ls /app/src; find /app -iname 'claude*.md' -not -path '/app/.venv/*'
for each in ffmpeg pdftoppm curl; do command -v $each; done
find / -name _bundled -not -path '/proc/*' 2>/dev/null | grep -o claude_agent_sdk"""

    def has(target: str) -> list[str]:
        its = ("run", "--rm", "--network", "none", "--entrypoint", "sh", build(target), "-c", look)
        return [each.rpartition("/")[2] for each in docker(*its).stdout.split()]

    assert has("app") == ["raven", "raven_interface"]
    assert has("agent") == ["raven_agent", "raven_interface", "ffmpeg", "pdftoppm", "curl", "claude_agent_sdk"]
