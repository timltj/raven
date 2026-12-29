"""A made-up MLflow. It keeps what it gets, unless it is off."""

from raven.agent.traces.forgotten import Forgotten, Which
from raven.agent.traces.trace import Feedback, Refused, Trace


class FakeMlflow:
    def __init__(self) -> None:
        self.is_on = True
        self.waits = False  # Then what comes is on its way, until `arrive`.
        self.on_the_way: list[Trace | Feedback | Refused] = []
        self.came: list[Trace] = []  # Also those that nobody keeps.
        self.traces: list[Trace] = []
        self.kept: list[str] = []  # In which order a trace came and something was deleted.
        self.feedback: dict[
            str, tuple[str, str]
        ] = {}  # By the run: what became of its draft, and how the app knows it.
        self.failed: dict[str, str] = {}  # By the run: why its answer was no good, or why there was none.
        self.is_away = False
        self._forgotten: Forgotten | None = None

    def obey(self, forgotten: Forgotten) -> None:
        self._forgotten = forgotten
        forgotten.wake = self._delete
        self._delete()

    def _delete(self) -> None:
        if self._forgotten and self._forgotten.waits:
            self.is_away = not self.is_on
        if self.is_on and self._forgotten and self._forgotten.waits:
            self._forgotten.delete(self._delete_these)

    def _delete_these(self, which: Which) -> None:
        self.kept.append("deleted")
        self.traces = [each for each in self.traces if not which.has(each)]

    def __call__(self, new: Trace | Feedback | Refused) -> None:
        if self.waits:
            self.on_the_way.append(new)
            return
        if isinstance(new, Trace):
            self.came.append(new)
        self.is_away = not self.is_on
        if not self.is_on:
            return
        self._delete()
        if isinstance(new, Trace):
            if self._forgotten is None or self._forgotten.allows(new):
                self.kept.append("trace")
                self.traces.append(new)
                self.failed |= {new.run: new.why} if new.why else {}
        elif new.run not in {each.run for each in self.traces}:
            return
        elif isinstance(new, Refused):
            self.failed.setdefault(new.run, new.why.value)
        else:
            self.feedback.setdefault(new.run, (new.value, new.how))

    def arrive(self) -> None:
        self.waits = False
        while self.on_the_way:
            self(self.on_the_way.pop(0))

    def answers(self) -> bool:
        return self.is_on

    @property
    def became(self) -> list[str]:
        """What became of each draft, in one word and in the order of the runs."""
        return [self.feedback[each.run][0] for each in self.traces if each.run in self.feedback]
