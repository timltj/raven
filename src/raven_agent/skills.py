"""Know-how that Claude reads when a task needs it, as the Agent SDK does it: a folder with a `SKILL.md` for each skill.

    raven_agent/claude/skills/drafting  one of ours. It is in the image, so an update changes it, and Claude can't
    work/.claude/skills/drafting         a link to it, because the SDK looks here
    work/.claude/skills/plan-a-trip      one that Claude wrote for the owner. It is on the volume, and only Claude changes it

A skill can be turned off, or Claude doesn't load it. So what protects the owner is in `claude/raven.md` and
`claude/every-card.md`. Nothing from a chat may be in one of ours.
"""

import re
from pathlib import Path

from raven_interface.work import Settings, SkillChoice

OURS = Path(__file__).parent / "claude/skills"
DRAFTING, STICKERS = "drafting", "choosing-stickers"
# Those that the SDK brings. Nearly all are for people who write code, and the deep research starts many agents. `test_agent_in_docker.py` fails if it has a new one.
OF_THE_SDK = (
    *("batch", "claude-api", "code-review", "dataviz", "debug", "deep-research", "doctor", "fewer-permission-prompts"),
    *("loop", "plugin-authoring", "run", "run-skill-generator", "schedule", "simplify", "update-config", "verify"),
    "workflow-authoring",
)
# As the SDK wants them, and short enough for a button of Telegram.
NAME = re.compile(r"[a-z0-9][a-z0-9-]{0,39}")
ABOUT = re.compile(r"^description:[ \t]*(?:[>|][+-]?[ \t]*\n)?(.*(?:\n[ \t]+.*)*)", re.MULTILINE)


class Skills:
    def __init__(self, work: Path, ours: Path = OURS) -> None:
        """`work` is the work folder of Claude."""
        self._folder = work / ".claude/skills"
        self._ours = {path.parent.name: path.parent for path in sorted(ours.glob("*/SKILL.md"))}

    def texts(self) -> dict[str, str]:
        """The skills in the folder by their name, ours first. Claude can write or delete one at any moment."""
        self._link_ours()
        found = {name: _read(path) for name, path in self._ours.items()}
        for path in sorted(self._folder.glob("*/SKILL.md")):
            if NAME.fullmatch(path.parent.name):
                found.setdefault(path.parent.name, _read(path.parent))
        return found

    def choices(self) -> list[SkillChoice]:
        return [
            SkillChoice(id=name, about=_about(text), is_ours=name in self._ours) for name, text in self.texts().items()
        ]

    def on(self, chosen: Settings) -> list[str]:
        return [name for name in self.texts() if name not in chosen.skills_off]

    def off(self, chosen: Settings) -> list[str]:
        """Also those of the SDK that nobody can turn on, unless Claude wrote one with that name."""
        there = self.texts()
        of_the_sdk = [name for name in OF_THE_SDK if name not in there]
        return [*of_the_sdk, *(name for name in there if name in chosen.skills_off)]

    def _link_ours(self) -> None:
        self._folder.mkdir(parents=True, exist_ok=True)
        for link in self._folder.iterdir():
            if link.is_symlink() and not link.exists():  # One of ours that an update took away.
                link.unlink()
        for name, ours in self._ours.items():
            its = self._folder / name
            if its.is_symlink() and its.readlink() == ours:
                continue
            if its.exists():  # Claude took the name, perhaps before an update brought it. Its skill gets another one.
                its.rename(self._free(name))
            its.symlink_to(ours)

    def _free(self, name: str) -> Path:
        number = 2
        while (path := self._folder / f"{name}-{number}").exists():
            number += 1
        return path


def as_text(*names: str) -> str:
    """Ours, for the prompt of a side session: it has no tool to load one."""
    return "\n\n".join(_read(OURS / name).partition("\n---\n")[2].strip() for name in names)


def _read(folder: Path) -> str:
    try:
        return (folder / "SKILL.md").read_text(encoding="utf-8", errors="replace")
    except OSError:  # Claude deletes it just now.
        return ""


def _about(text: str) -> str:
    """Its description, on one line. Claude wrote it, perhaps with words of a stranger."""
    found = ABOUT.search(text.partition("\n---")[0])
    return " ".join(found[1].split()).strip("\"'") if found else ""
