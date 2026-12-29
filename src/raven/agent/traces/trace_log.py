"""What the log says about the traces: that something was deleted from them, and that MLflow gives no answer. Each one once, and
not at each try. Only the loop may write to the log, so the thread that sends the traces says nothing itself."""

from typing import Protocol

from raven.agent.traces.deletion import Deletion
from raven.agent.traces.trace import Feedback, Refused, Trace
from raven.core import events as E
from raven.core.log import Log


class Mlflow(Protocol):
    """Where the traces go: `MlflowExporter`, or a made-up one in the tests."""

    def __call__(self, new: Trace | Feedback | Refused) -> object:
        """Keep it. It never waits, and never fails."""

    def answers(self) -> bool:
        """If it works now. This can take a second."""

    @property
    def is_away(self) -> bool:
        """If the last try to reach it failed. It never waits."""

    def obey(self, forgotten: Deletion) -> object:
        """From now on, delete what is noted there, before any new trace is kept."""


class TraceLog:
    def __init__(self, forgotten: Deletion, mlflow: Mlflow | None, log: Log) -> None:
        self._forgotten = forgotten
        self._mlflow = mlflow
        self._log = log
        self._was_away = False

    def tell(self) -> None:
        if self._mlflow and (is_away := self._mlflow.is_away) != self._was_away:
            self._was_away = is_away
            self._log.event(E.MLFLOW_FAILS if is_away else E.MLFLOW_WORKS)
        if self._forgotten.has_deleted():
            self._log.event(E.TRACES_DELETED)
