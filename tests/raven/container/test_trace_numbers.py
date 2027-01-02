"""The numbers that show if a change made the runs cheaper or faster. That no text gets into them is in `test_traces_in_docker.py`,
with the real MLflow."""

from datetime import UTC, datetime

from tests.raven.container.trace_numbers import Run, table

NIGHT, NOON = datetime(2026, 12, 24, 1, tzinfo=UTC), datetime(2026, 12, 24, 12, tzinfo=UTC)
RUNS = [
    Run("reply", NIGHT, dollars=0.10, seconds=10, given=1000, cached=0),
    Run("reply", NIGHT, dollars=0.20, seconds=20, given=1000, cached=0),
    Run(
        "reply", NIGHT, dollars=9.00, seconds=900, given=2000, cached=1000
    ),  # One that stands out moves the middle little.
    Run("save", NIGHT, dollars=0.03, seconds=7, given=100, cached=50),
    Run("reply", NOON, dollars=0.05, seconds=5, given=1000, cached=900),
]


def test_each_kind_has_its_usual_run_and_the_share_from_the_cache() -> None:
    assert [line.split() for line in table(RUNS[:4]).splitlines()] == [
        ["kind", "runs", "dollars", "seconds", "cached"],
        ["reply", "3", "0.200", "20.0", "25%"],
        ["save", "1", "0.030", "7.0", "50%"],
    ]


def test_a_time_puts_before_and_after_side_by_side() -> None:
    first, _, *kinds = [line.split() for line in table(RUNS, since=NOON).splitlines()]
    assert first == ["before", "since", "then"]
    assert kinds == [
        ["reply", "3", "0.200", "20.0", "25%", "1", "0.050", "5.0", "90%"],
        ["save", "1", "0.030", "7.0", "50%", "0", "-", "-", "-"],
    ]
