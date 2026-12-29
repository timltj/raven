# Coding standards

For whoever reviews a change. Here is only what needs judgement: what a program can check has a check, in `pyproject.toml` or in a test, and doesn't belong here. The safety rules are in [DESIGN.md](DESIGN.md#safety-rules-each-one-needs-a-test).

## The code

- **Claude decides, and code only guards.** Code that second-guesses an answer of Claude goes, unless it keeps something from being lost or sent. Then its comment says what.
- **The Agent SDK as it comes.** What it does by default isn't built again. A setting that differs from the default has its reason beside it.
- **One place for each thing.** Reading a file, escaping a text or ending a side session is one helper that all use. This matters most for a guard, because a copy of it gets forgotten.
- **Code goes with its last use.** Look in `tests/` too, also in the shell scripts there.
- **A file has one reason to change.** If a change adds a second one, the new part gets a file of its own.
- **Names come from the [glossary](GLOSSARY.md),** and never from its lists of words to avoid. For all else, take the usual term of the trade.
- **A comment says why.** What the code does is in its names.
- **The `__init__.py` of a folder says what is in it,** and is still true after the change.

## The tests

- **A test earns its place.** It fails for a mistake that no other test catches, and somebody could really make that mistake. A constant, a text, or what mypy and pydantic check needs none.
- **One case for each path through the code.** Ten inputs that take the same path are one case.
- **As low as it goes.** What a plain function decides is tested there. A test with Docker is only for what the real containers, the real Agent SDK, Envoy or MLflow alone can show.
- **CI takes at most about three minutes** for a pull request. A test that takes over two seconds needs a reason.

## The texts

- What the owner reads is short and sounds spoken, without a word that only a developer knows.
- The README stays short, and details go into `docs/`.
- Documents say what is tested and how to run it. The results of a run stay out of the repository.
- We say "Agent SDK", and "Claude Code" only for the program of that name.
