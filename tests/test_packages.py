"""The bot and the agent are two programs in two containers. Neither imports the other, and all that both know is in
`raven_interface`. The import is neither: it fills the data of the bot, and reads the chats as the agent does."""

import ast
from pathlib import Path

import pytest

SRC = Path(__file__).parents[1] / "src"
MAY_IMPORT = {
    "raven_interface": {"raven_interface"},
    "raven": {"raven", "raven_interface"},
    "raven_agent": {"raven_agent", "raven_interface"},
    "raven_import": {"raven_import", "raven", "raven_agent", "raven_interface"},
}


def imported(source: str) -> set[str]:
    """Our packages that a module imports."""
    found = set()
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.Import):
            found |= {alias.name.split(".")[0] for alias in node.names}
        elif isinstance(node, ast.ImportFrom):
            found.add((node.module or "").split(".")[0])
    return {name for name in found if name.startswith("raven")}


def test_each_package_has_its_rule() -> None:
    assert {path.parent.name for path in SRC.glob("*/__init__.py")} == MAY_IMPORT.keys()


@pytest.mark.parametrize("package", MAY_IMPORT)
def test_a_package_imports_only_what_it_may(package: str) -> None:
    wrong = {
        str(path.relative_to(SRC)): found
        for path in sorted((SRC / package).rglob("*.py"))
        if (found := imported(path.read_text()) - MAY_IMPORT[package])
    }
    assert wrong == {}
