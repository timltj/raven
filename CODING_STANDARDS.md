# Coding standards

For a review. These are defaults: a good reason beats each of them. What a tool or a test checks isn't here, and the safety rules are in [the architecture](docs/architecture.md#safety-rules).

## Code

- **PEP 8, as ruff checks it.**
- **Claude decides, and code only guards.** Code that second-guesses an answer of Claude is worth it only if it keeps something from being lost or sent.
- **The Agent SDK as it comes.** Use what it does by default before you build it. Where a setting differs, say why beside it.
- **One helper for each guard**, such as the escaping of a text, because a copy of it gets forgotten.
- **The standard industry term**, or the word in the [glossary](GLOSSARY.md) if the thing has one. An exception ends in `Error`.

## Tests

- **A test is for a mistake that somebody could really make** and that no other test, mypy or pydantic catches. One case for each path through the code is enough.
- **Test as low as it goes.** Docker is for what only the real containers, the real Agent SDK, Envoy or MLflow can show.
- **Code that waits, or does something once a day,** has a test for a sleep of the host, for both clock changes, and for a setting that changes in between.
- **Keep CI near three minutes** for a pull request, so that a change goes live fast.

## Documentation

- What the owner reads is short and sounds spoken, without a word that only a developer knows.
- The README stays short, and details go into `docs/`.
- The results of a test run stay out of the repository.

## Git

- **The name of a branch says what kind of change it is**, and then what it does, in a few lowercase words with hyphens: `fix/two-digests-in-one-day`. It has no name of a person, no date and no number.

  | Prefix | For |
  |---|---|
  | `feature/` | Something new, or behavior that changes |
  | `fix/` | A bug |
  | `perf/` | The same behavior, faster or cheaper |
  | `refactor/` | The same behavior, in cleaner code |
  | `docs/` | Only documents |
  | `test/` | Only tests |
  | `chore/` | CI, tools, dependencies and settings |

  Dependabot names its own branches. Choose the name before the pull request: a new one on GitHub closes it.
- **The title of a commit and of a pull request is a plain sentence**, without a prefix: "Read a chat's files again only when they changed".
- **A pull request is merged with squash**, so it is one commit on `main`.
- **A review reads a fixed commit, in a worktree of its own.** Else files change while it reads them.
