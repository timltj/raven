"""The pictures are the ones that their code draws, each link in the documents leads somewhere, and the lines that open a
backup without Raven do that."""

import getpass
import re
import subprocess
import sys
import tarfile
from pathlib import Path

import pytest

from raven_import import backup
from tests.raven_import.test_backup import ENV, PASSWORD, agent_of, host_files

ROOT = Path(__file__).parents[1]
ART = ROOT / "docs/art"
PAGES = [*ROOT.glob("*.md"), *(ROOT / "docs").rglob("*.md")]
LINK = re.compile(r"""\]\((?!https?:)([^)\s]+)\)|(?:src|srcset)="(?!https?:)([^"]+)\"""")


def test_the_pictures_match_their_code(tmp_path: Path) -> None:
    subprocess.run([sys.executable, ART / "draw.py", tmp_path], check=True)
    drawn = {each.name: each.read_text(encoding="utf-8") for each in tmp_path.iterdir()}
    assert drawn == {each.name: each.read_text(encoding="utf-8") for each in ART.glob("*.svg")}


def test_each_link_leads_somewhere() -> None:
    wrong = []
    for page in PAGES:
        for found in LINK.finditer(page.read_text(encoding="utf-8")):
            path, _, heading = (found[1] or found[2]).partition("#")
            target = page.parent / path if path else page
            if not target.exists() or (heading and heading not in _headings(target)):
                wrong.append(f"{page.relative_to(ROOT)}: {found[0]}")
    assert PAGES and wrong == []


def _headings(page: Path) -> set[str]:
    """As GitHub names them in a link."""
    lines = re.findall(r"^#+ (.+)$", page.read_text(encoding="utf-8"), flags=re.MULTILINE)
    return {re.sub(r"[^\w\- ]", "", line.lower()).replace(" ", "-") for line in lines}


def test_a_backup_opens_with_the_lines_of_the_setup_guide(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    guide = (ROOT / "docs/getting-started.md").read_text(encoding="utf-8")
    lines = re.findall(r"<!-- a test runs exactly these lines -->\n```python\n(.*?)```", guide, flags=re.DOTALL)
    assert len(lines) == 1
    assert "raven" not in lines[0]  # Nothing of Raven is needed for it.

    data = tmp_path / "data"
    (data / "chats/2001").mkdir(parents=True)
    (data / "app.json").write_text("{}")
    (data / "version").write_text("1\n")
    (data / "chats/2001/history.jsonl").write_text("made-up words\n")
    (agent_of(data) / "work").mkdir()
    (agent_of(data) / "work/CLAUDE.md").write_text("made-up memory\n")
    (tmp_path / "a.backup").write_bytes(backup.work("save", PASSWORD + host_files(), data, agent_of(data)))

    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(sys, "argv", ["open_backup.py", "a.backup"])
    monkeypatch.setattr(getpass, "getpass", lambda: PASSWORD.decode().rstrip("\n"))
    exec(lines[0], {})  # noqa: S102 (our own lines, from the guide)

    with tarfile.open("backup.tgz") as pack:
        opened = {each.name: file.read().decode() for each in pack if (file := pack.extractfile(each))}
    assert opened["data/chats/2001/history.jsonl"] == "made-up words\n"
    assert opened["agent/work/CLAUDE.md"] == "made-up memory\n"
    assert opened["host/.env"] == ENV
    assert opened["host/me/voice.md"] == "PRIVATE-VOICE"
