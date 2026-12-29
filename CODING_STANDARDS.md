# Coding standards

For a review. These are defaults: a good reason beats each of them. What a tool or a test checks isn't here, and the safety rules are in [the architecture](docs/architecture.md#safety-rules).

## The code

- **Claude decides, and code only guards.** Code that second-guesses an answer of Claude is worth it only if it keeps something from being lost or sent.
- **The Agent SDK as it comes.** Use what it does by default before you build it. Where a setting differs, say why beside it.
- **One helper for each guard**, such as the escaping of a text, because a copy of it gets forgotten.
- **The usual term of the trade**, or the word in the [glossary](GLOSSARY.md) if the thing has one.

## The tests

- **A test is for a mistake that somebody could really make** and that no other test, mypy or pydantic catches. One case for each path through the code is enough.
- **Test as low as it goes.** Docker is for what only the real containers, the real Agent SDK, Envoy or MLflow can show.
- **Keep CI near three minutes** for a pull request, so that a change goes live fast.

## The texts

- What the owner reads is short and sounds spoken, without a word that only a developer knows.
- The README stays short, and details go into `docs/`.
- The results of a test run stay out of the repository.
- We say "Agent SDK", and "Claude Code" only for the program of that name.
