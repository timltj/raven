"""The images, and what they don't have."""

from tests.conftest import Build
from tests.raven.container.run import docker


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
