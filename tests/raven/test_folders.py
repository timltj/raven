"""The bot is ordered by feature. A feature uses only the shared parts and never another feature, so that nobody has to read a
second one to change the first. `docs/adrs/0025-the-bot-is-ordered-by-feature.md` says why."""

import ast
from pathlib import Path

import pytest

import raven

APP = Path(raven.__file__).parent
# From the bottom to the top. Each one uses only the ones before it.
SHARED = ["core", "telegram", "chats", "agent"]
FEATURES = ["conversation", "cards", "memory", "stickers", "pages"]
# The files beside the folders, such as `app.py`, connect the features. They may use all of them, and no folder uses them.


def imported(source: str) -> set[str]:
    """All that a module imports from the app, such as `chats.chats.Chats`."""
    modules = set()
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.Import):
            modules |= {alias.name for alias in node.names}
        elif isinstance(node, ast.ImportFrom):
            assert node.level == 0, "Write the whole name of the module, so that a search finds it."
            modules |= {f"{node.module}.{alias.name}" for alias in node.names}
    return {module.removeprefix("raven.") for module in modules if module.startswith("raven.")}


def module_of(name: str) -> str:
    """The module that has this name in it: `chats.chats` for `chats.chats.Chats`."""
    parts = name.split(".")
    longest_first = (".".join(parts[:count]) for count in range(len(parts), 0, -1))
    return next(each for each in longest_first if _path(each).with_suffix(".py").exists() or _path(each).is_dir())


def part_of(module: str) -> str:
    """The shared part or the feature to which it belongs. For a file beside the folders, its own name."""
    return module.split(".")[0]


def may_use(part: str) -> set[str]:
    return {*SHARED[: SHARED.index(part) + 1]} if part in SHARED else {*SHARED, part}


def wrong_in(module: str, source: str) -> set[tuple[str, str]]:
    allowed = may_use(part_of(module))
    return {(module, used) for name in imported(source) if part_of(used := module_of(name)) not in allowed}


def _path(module: str) -> Path:
    return APP / module.replace(".", "/")


def test_each_folder_is_a_shared_part_or_a_feature() -> None:
    assert {path.parent.name for path in APP.glob("*/__init__.py")} == {*SHARED, *FEATURES}


def test_a_feature_uses_only_the_shared_parts_and_a_shared_part_only_the_ones_before_it() -> None:
    found = set[tuple[str, str]]()
    for path in APP.glob("*/**/*.py"):
        found |= wrong_in(".".join(path.relative_to(APP).with_suffix("").parts), path.read_text())
    assert found == set()


@pytest.mark.parametrize(
    ("module", "source"),
    [
        ("pages.new", "from raven.cards.cards import Cards"),
        ("cards.new", "import raven.conversation.conversation"),
        ("conversation.new", "from raven.memory import learning"),
        ("telegram.new", "from raven.chats.chats import Chats"),
        ("chats.new", "from raven.agent.health import Health"),
        ("agent.new", "from raven.stickers.stickers import Stickers"),
        ("core.new", "from raven.settings import Settings"),
        ("pages.new", "from raven.app import connect"),
    ],
)
def test_the_look_at_the_imports_finds_a_wrong_one(module: str, source: str) -> None:
    assert len(wrong_in(module, source)) == 1
