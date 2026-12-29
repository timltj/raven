"""The image of the bot: what its program is, how it checks the settings, and what it doesn't have."""

from pathlib import Path

from tests.conftest import ROOT, Build
from tests.raven.container.run import docker


def test_the_program_of_the_image_is_the_app(image: str) -> None:
    done = docker("run", "--rm", "--network", "none", "--read-only", "--tmpfs", "/app/data:mode=1777", image)
    assert done.returncode == 1 and "There is no .env" in done.stderr


def test_the_image_checks_the_settings_as_the_start_script_asks_it_to(image: str, tmp_path: Path) -> None:
    env, sample = tmp_path / ".env", (ROOT / ".env.sample").read_text()
    for name, value in (
        ("TELEGRAM_TOKEN", "12:MADE-UP"),
        ("API_KEY", "MADE-UP"),
        ("PRONOUNS", "she/her"),
        ("NAME", "Zoë"),
    ):
        sample = sample.replace(f"{name}=\n", f"{name}={value}\n")
    mine = tmp_path / "me"
    mine.mkdir()
    for file in ("voice.md", "facts.md"):
        (mine / file).write_text("MADE-UP\n")
    for zone, me, code, said in (
        ("Europe/Berlin", mine, 0, ""),
        ("Berlin", mine, 1, "RAVEN_TIME_ZONE must be"),
        # Older names, which the list that `.env.sample` links to has too. Debian alone doesn't know them.
        *((zone, mine, 0, "") for zone in ("US/Pacific", "Asia/Calcutta", "Europe/Kiev")),
        ("Europe/Berlin", ROOT / "example", 1, "me/facts.md is still the example"),
        ("Europe/Berlin\nRAVEN_MODEL=claude-old", mine, 0, "These lines in .env do nothing any more"),
    ):
        env.write_text(sample.replace("ZONE=\n", f"ZONE={zone}\n"))
        env.chmod(0o600)
        done = docker(
            *("run", "--rm", "--network", "none", "--read-only", "--cap-drop", "ALL", "-v", f"{env}:/app/.env:ro"),
            *("--tmpfs", "/tmp:mode=1777", "--tmpfs", "/app/data:mode=1777"),
            *("-v", f"{me}:/app/me:ro", image, "raven", "check"),
        )
        assert done.returncode == code and "MADE-UP" not in done.stdout + done.stderr
        assert said in done.stderr if said else done.stderr == ""


def test_the_bot_never_starts_with_the_login_of_claude(image: str, tmp_path: Path) -> None:
    env = tmp_path / ".env"
    env.write_text((ROOT / ".env.sample").read_text().replace("API_KEY=\n", "API_KEY=MADE-UP\n"))
    env.chmod(0o600)
    its = ("--network", "none", "--read-only", "--tmpfs", "/app/data:mode=1777", "-v", f"{env}:/app/.env:ro")
    done = docker("run", "--rm", *its, image)
    assert done.returncode == 1 and "only the proxy may have it" in done.stderr and "MADE-UP" not in done.stderr


def test_no_image_has_the_rules_for_coding_agents(build: Build) -> None:
    """Claude in the agent would read a `CLAUDE.md` there as its own."""
    assert (ROOT / "src/raven/CLAUDE.md").exists() and (ROOT / "src/raven_agent/CLAUDE.md").exists()
    look = "find /app -iname 'claude*.md' -not -path '/app/.venv/*'; ls /app/src"
    for target, folders in (
        ("app", ["raven", "raven_interface"]),
        ("agent", ["raven_agent", "raven_interface"]),
        ("import", ["raven", "raven_agent", "raven_import", "raven_interface"]),
    ):
        its = ("run", "--rm", "--network", "none", "--entrypoint", "sh")
        assert docker(*its, build(target), "-c", look).stdout.split() == folders


def test_each_image_has_only_what_its_part_needs(build: Build) -> None:
    """The bot runs no Claude and opens no attachment."""
    look = "for each in ffmpeg pdftoppm curl; do command -v $each; done; find / -name '_bundled' -not -path '/proc/*' 2>/dev/null"
    found = {
        target: docker("run", "--rm", "--network", "none", "--entrypoint", "sh", build(target), "-c", look).stdout
        for target in ("app", "agent")
    }
    assert found["app"] == ""
    assert [name for name in ("ffmpeg", "pdftoppm", "curl", "claude_agent_sdk") if name not in found["agent"]] == []
