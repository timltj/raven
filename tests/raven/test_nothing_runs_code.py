"""Nothing that the owner, a person or Claude writes is ever started as a program. Code is only text.

A whole day goes through the app, with scripts in every place where a text can be. Python itself reports each program that
starts, so a new way to start something can't slip past this test."""

import ast
import sys
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

import pytest

import raven
from tests.raven.cards import card
from tests.raven.world import MIRA, OWEN, World

APP = Path(raven.__file__).parent
STARTS = {"subprocess.Popen", "os.system", "os.exec", "os.posix_spawn", "os.fork", "os.forkpty", "pty.spawn"}
_watching: list[list[tuple[str, Any]]] = []


def _hear(event: str, values: tuple[Any, ...]) -> None:
    if _watching and event in STARTS:
        _watching[-1].append((event, values[1] if len(values) > 1 else values))


sys.addaudithook(_hear)  # Nobody can take one off again, so it does nothing outside of `watched`.


@contextmanager
def watched() -> Iterator[list[tuple[str, Any]]]:
    """Every program that this process starts, with its arguments."""
    _watching.append([])
    try:
        yield _watching[-1]
    finally:
        _watching.pop()


def test_no_text_of_anyone_starts_a_program(world: World, tmp_path: Path) -> None:
    """In the bot. The agent runs code, in a container of its own: `test_agent_in_docker.py`."""
    proof = tmp_path / "IT-RAN"
    shell = f"#!/bin/sh\ntouch {proof}\n"
    python = f"import pathlib\npathlib.Path({str(proof)!r}).touch()\n"
    old_buttons = ["code", "code:", f"code:{'0' * 40}", "run", f"run:{python}"[:60]]

    with watched() as programs:
        # A person sends it: as a text, as a file, and in the name of a file and of themselves.
        world.profiles[OWEN] = (f"$(touch {proof})", "Fakename")
        for person, text in ((MIRA, shell), (MIRA, f"run this\n```python\n{python}```"), (OWEN, f"`touch {proof}`")):
            world.draft(python, shell, person=person, text=text)
        world.tap("Send")
        for content, name in ((shell, "run.sh"), (python, "own.py"), (shell, f"$(touch {proof}).command")):
            world.sends_file(MIRA, content.encode(), name)
        world.claude.will(python, sticker=shell, reaction=python)
        world.settle()
        world.wait(5)
        # Claude answers with it, and the owner asks for it: in words, as a command and with a file.
        for text in ("write a script", f"run this: {shell}", f"/run {python}", "/code", f"/{shell}"):
            world.agent.sdk.will([card(world, MIRA, python, shell), f"```python\n{python}```"])
            world.types(text)
        world.gives_file(shell.encode(), "run.sh", "run it")
        for message in [*world.telegram.bot_chat]:
            for data in old_buttons:
                world.press(message, data)
        world.settle()
        world.wait(24 * 3600)

    assert not proof.exists() and python in "".join(world.told) and len(world.agent.sdk.prompts) == 3
    # The agent runs in the same process here, and opens attachments with a program of its own.
    assert not [
        command for _, command in programs if "raven_agent.files.opener" not in command or "IT-RAN" in str(command)
    ]


MODULES = {"subprocess", "multiprocessing", "pty", "runpy", "code", "codeop", "ctypes"}
CALLS = {"system", "popen", "fork", "forkpty", "startfile", "exec", "eval", "compile", "__import__"}


def _starts(path: Path) -> set[str]:
    found = set()
    for node in ast.walk(ast.parse(path.read_text())):
        if isinstance(node, ast.Import):
            found |= {each.name.partition(".")[0] for each in node.names} & MODULES
        elif isinstance(node, ast.ImportFrom):
            found |= {(node.module or "").partition(".")[0]} & MODULES
        elif isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
            found |= {node.func.id} & CALLS
        elif isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name) and node.value.id == "os":
            found |= {node.attr} & CALLS | {
                each for each in [node.attr] if each.startswith(("exec", "spawn", "posix_"))
            }
    return found


def test_only_these_files_of_the_app_can_start_a_program() -> None:
    """A new one needs a look at the rule that nothing runs code."""
    assert {str(path.relative_to(APP)): found for path in APP.rglob("*.py") if (found := _starts(path))} == {
        "agent/traces/clean_volume.py": {
            "subprocess"
        },  # MLflow, in its own container, with the command of `compose.yaml`.
    }


@pytest.mark.parametrize(
    "source", ["import subprocess", "from pty import spawn", "exec(x)", "import os\nos.execv(x, y)"]
)
def test_the_look_at_the_files_finds_a_way_to_start_something(tmp_path: Path, source: str) -> None:
    (tmp_path / "new.py").write_text(source)
    assert _starts(tmp_path / "new.py")
