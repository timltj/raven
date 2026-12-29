"""The table of all log codes in `docs/logging.md` is the catalogue in `core/events.py`.

After a change there, write the table again: uv run python -m tests.raven.core.test_log_table
"""

from pathlib import Path

from raven.core.events import catalogue

README = Path(__file__).parents[3] / "docs/logging.md"
BEGIN, END = "<!-- log codes: made from core/events.py -->\n", "<!-- end of the log codes -->"


def table() -> str:
    rows = [f"| `{each.code}` | `{each.name}` | {each.severity.name} | {each.meaning} |\n" for each in catalogue()]
    return "".join(["| Code | Name | Severity | What it means, and what to do |\n", "|---|---|---|---|\n", *rows])


def test_the_readme_has_every_code_as_it_is_in_the_catalogue() -> None:
    before, _, rest = README.read_text(encoding="utf-8").partition(BEGIN)
    there, end, after = rest.partition(END)
    assert end and there == table(), "Run the command at the top of this file."
    assert not any(each.code in before + after for each in catalogue() if each.code != "AUTH-001")


if __name__ == "__main__":
    start, _, rest = README.read_text(encoding="utf-8").partition(BEGIN)
    README.write_text(start + BEGIN + table() + END + rest.partition(END)[2], encoding="utf-8")
