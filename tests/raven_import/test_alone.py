"""The import is beside the app, and the app can do without it."""

from pathlib import Path

import raven


def test_the_app_knows_nothing_of_the_import() -> None:
    app = Path(raven.__file__).parent
    assert [path.name for path in app.rglob("*.py") if "raven_import" in path.read_text()] == []
