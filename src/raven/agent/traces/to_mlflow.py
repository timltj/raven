"""Sends traces, and what became of their drafts, to the MLflow in the container beside the app, in a thread of its own, so that no run waits for it.

The address is no setting: a trace has the real text, and that never goes to another server. Only this file knows MLflow.
It is loaded with the first trace, because that takes two seconds and 100 MB.
"""

import json
import logging
import os
import warnings
from contextlib import suppress
from queue import Empty, Full, Queue
from threading import Event, Thread
from time import monotonic
from typing import Any
from urllib.request import Request, urlopen

from raven.agent.traces.forgotten import CONVERSATION, Forgotten, What, Which
from raven.agent.traces.trace import ALL, Feedback, Refused, Trace

ADDRESS = "http://mlflow:5000"  # The name of the service in `container/compose.yaml`. Nothing outside can use it.
EXPERIMENT = "Raven"
DRAFT = "draft"  # The name of the feedback.
FAILED = "failed"  # The tag with the reason. All runs that failed have it, whoever noticed.
MOST_WAITING = 50  # Traces and feedback. One more is dropped, because MLflow must be away.
MOST_KEPT = 1000  # Of what is said later about a trace, while MLflow is away. It has no text, so it is small.
LONGEST_TAG = 4000  # Characters. MLflow cuts off what is longer.
QUICK = 1.0  # Seconds to see if it answers. The loop of the app waits for that.
SECONDS = 5  # For each request.
AGAIN = 60  # Seconds until it tries once more to delete what must go.
LATE = 60  # So long, MLflow can still be at work on a request for which nobody waits any more.
AT_ONCE = 100  # Traces in one request to delete some. MLflow takes no more.
ENVIRONMENT = {
    "MLFLOW_DISABLE_TELEMETRY": "true",
    "DO_NOT_TRACK": "true",
    "MLFLOW_DISABLE_AGENT_HINT": "1",
    "MLFLOW_ENABLE_ASYNC_TRACE_LOGGING": "false",  # This file has its own thread.
    "MLFLOW_HTTP_REQUEST_TIMEOUT": str(SECONDS),
    "MLFLOW_HTTP_REQUEST_MAX_RETRIES": "0",
    # Only what this file sends gets there, and never a span of another library in this process.
    "MLFLOW_USE_DEFAULT_TRACER_PROVIDER": "true",
    "MLFLOW_ENABLE_OTLP_EXPORTER": "false",  # Else OTEL_EXPORTER_OTLP_TRACES_ENDPOINT would be another address.
}


class ToMlflow:
    def __init__(self, address: str = ADDRESS) -> None:
        """Another address is only for made-up traces."""
        self._address = address
        self._waiting = Queue[Trace | Feedback | Refused | None](MOST_WAITING)  # None only wakes the thread.
        self._mlflow: Any = None
        self._experiment = ""
        self._forgotten: Forgotten | None = None
        # What is still to say about traces that MLflow can have, by the run. The first one of each kind counts.
        self._to_say = dict[tuple[type, str], Feedback | Refused]()
        self.is_away = False  # The last piece of work that needed it failed.
        self._has_reached_it = False  # In this piece of work.
        # When it last sent something for so long that a part of it can still arrive. At first, nobody knows what the app sent
        # right before it started again.
        self._slow_at = monotonic()
        Thread(target=self._send_all, daemon=True).start()

    def __call__(self, new: Trace | Feedback | Refused) -> None:
        """Never waits. If MLflow is away, a trace is lost, and nothing else. What is about an earlier trace comes later."""
        with suppress(Full):
            self._waiting.put_nowait(new)

    def obey(self, forgotten: Forgotten) -> None:
        """From now on, delete what is noted there, before anything new is sent. Call it before the first trace."""
        self._forgotten = forgotten
        if forgotten.is_new:  # Then there were no traces before this start.
            self._slow_at = -LATE * 1.0
        forgotten.wake = self._wake
        self._wake()

    def _wake(self) -> None:
        with suppress(Full):  # Then it has enough to do, and deletes first.
            self._waiting.put_nowait(None)

    def answers(self) -> bool:
        """If MLflow works now. In a thread of its own, because the search for its name has no limit of time."""
        works = Event()

        def ask() -> None:
            with suppress(Exception):
                self._check_health(QUICK)
                works.set()

        Thread(target=ask, daemon=True).start()
        return works.wait(QUICK)

    def finish(self) -> None:
        """Wait until all of them are sent. The app never does, only the made-up run does."""
        self._waiting.join()

    def _send_all(self) -> None:
        while True:
            try:
                new = self._waiting.get(timeout=AGAIN)
            except Empty:
                self._work(None)
                continue
            self._work(new)
            self._waiting.task_done()

    def _work(self, new: Trace | Feedback | Refused | None) -> None:
        if isinstance(new, Feedback | Refused) and len(self._to_say) < MOST_KEPT:
            self._to_say.setdefault((type(new), new.run), new)
        self._has_reached_it = False
        try:
            self._delete()  # If this fails, nothing new is sent.
            if isinstance(new, Trace) and self._allows(new):
                mlflow, began = self._connect(), monotonic()
                try:
                    self._send(mlflow, new)
                finally:  # MLflow says nothing about an error, so only the time shows that it gave up.
                    if monotonic() - began >= SECONDS:
                        self._slow_at = monotonic()
            self._say_all()
            if self._has_reached_it:
                self.is_away = False
        except Exception:
            self._mlflow = None  # It can come back with an empty volume, and then needs its experiment again.
            self.is_away = True

    def _say_all(self) -> None:
        """While something must still go, it can be the trace that this is about. So it waits until that is over."""
        while self._to_say and not self._must_delete():
            its, new = next(iter(self._to_say.items()))
            mlflow = self._connect()
            del self._to_say[its]
            try:
                is_done = self._add(mlflow, new)
            except Exception:
                self._to_say[its] = new  # At the end, so that it holds up no other one.
                raise
            if not is_done:
                self._to_say[its] = new

    # --- what must go. Without the library of MLflow, so that it isn't loaded for this alone ---

    def _allows(self, trace: Trace) -> bool:
        return self._forgotten is None or self._forgotten.allows(trace)

    def _must_delete(self) -> bool:
        return self._forgotten is not None and self._forgotten.waits

    def _delete(self) -> None:
        if self._forgotten and self._forgotten.waits:
            self._check_health(SECONDS)
            self._forgotten.delete(self._delete_these, is_sure=monotonic() - self._slow_at > LATE)
            self._has_reached_it = True

    def _delete_these(self, which: Which) -> None:
        """Also in an experiment that the owner deleted on the page, because its traces are still there."""
        found = self._post("2.0/mlflow/experiments/search", {"max_results": 1000, "view_type": "ALL"})
        for experiment in [each["experiment_id"] for each in found.get("experiments", [])]:
            for search in _searches(which):
                self._delete_found(experiment, search)

    def _delete_found(self, experiment: str, search: str) -> None:
        where = [{"type": "MLFLOW_EXPERIMENT", "mlflow_experiment": {"experiment_id": experiment}}]
        asks = {"locations": where, "max_results": AT_ONCE, **({"filter": search} if search else {})}
        while found := self._post("3.0/mlflow/traces/search", asks).get("traces"):
            these = {"experiment_id": experiment, "request_ids": [each["trace_id"] for each in found]}
            if not self._post("3.0/mlflow/traces/delete-traces", these).get("traces_deleted"):
                raise RuntimeError("MLflow doesn't delete them")  # Else this would never end.

    def _post(self, path: str, body: dict[str, Any]) -> dict[str, Any]:
        headers = {"Content-Type": "application/json"}
        request = Request(f"{self._address}/api/{path}", json.dumps(body).encode(), headers)
        with urlopen(request, timeout=SECONDS) as answer:
            found: dict[str, Any] = json.load(answer)
            return found

    def _check_health(self, seconds: float) -> None:
        """Raises an error if MLflow doesn't answer."""
        with urlopen(f"{self._address}/health", timeout=seconds):
            pass

    def _connect(self) -> Any:
        self._check_health(SECONDS)  # Else each step would wait for an answer.
        self._has_reached_it = True
        if self._mlflow is None:
            os.environ.update(ENVIRONMENT)
            import mlflow
            import mlflow.entities

            # Their warnings can quote a trace, and nothing but the log of the app may print. Now, because MLflow sets its
            # own level when it is loaded.
            for library in ("mlflow", "opentelemetry", "urllib3"):
                logging.getLogger(library).setLevel(logging.CRITICAL + 1)
            warnings.filterwarnings("ignore", module="google.protobuf")

            mlflow.set_tracking_uri(self._address)
            # The tag opens its page with the traces, and not with the training of models.
            found = mlflow.set_experiment(EXPERIMENT)
            mlflow.set_experiment_tag("mlflow.experimentKind", "genai_development")
            self._experiment, self._mlflow = found.experiment_id, mlflow
        return self._mlflow

    def _send(self, mlflow: Any, trace: Trace) -> None:
        chats = " ".join(trace.chats)
        tags = {"run": trace.run, "kind": trace.kind, "chats": chats if len(chats) <= LONGEST_TAG else ALL}
        tags |= {"model": trace.model, "effort": trace.effort, **({FAILED: trace.why} if trace.why else {})}
        root = mlflow.start_span_no_context(
            trace.kind,
            span_type="AGENT",
            inputs={"request": trace.request, "instructions": trace.instructions},
            attributes={
                "mlflow.chat.tokenUsage": _usage(trace.tokens),
                "mlflow.llm.cost": {"input_cost": 0.0, "output_cost": 0.0, "total_cost": trace.cost},
            },
            tags=tags,
            metadata={"mlflow.trace.session": trace.session},
            experiment_id=self._experiment,
            start_time_ns=trace.began,
        )
        if trace.about:  # The list shows it in place of the beginning of the request.
            with mlflow.tracing.provider.safe_set_span_in_context(root):
                mlflow.update_current_trace(request_preview=trace.about)
        spans: dict[str, Any] = {}
        for step in trace.steps:
            span = mlflow.start_span_no_context(
                step.name,
                span_type="LLM" if step.is_claude else "TOOL",
                parent_span=spans.get(step.within, root),
                inputs=step.given,
                attributes={"tokens": json.dumps(step.tokens)} if step.tokens else {},
                start_time_ns=step.began,
            )
            spans[step.id] = span
            span.end(outputs=step.result, status="ERROR" if step.failed else "OK", end_time_ns=step.ended)
        answer = {"failed": trace.why} if trace.why else trace.answer
        root.end(outputs=answer, status="ERROR" if trace.why else "OK", end_time_ns=trace.ended)

    def _add(self, mlflow: Any, new: Feedback | Refused) -> bool:
        """If its trace was lost or deleted, nothing happens. The first one counts, because a step of the app can come
        twice. False if it must come later."""
        where = {"locations": [self._experiment], "filter_string": f"tags.run = '{new.run}'"}
        for trace in mlflow.search_traces(**where, max_results=1, return_type="list", include_spans=False):
            if self._must_delete():
                return False  # It can be one that must go, noted a moment ago.
            info = trace.info
            if isinstance(new, Refused):
                if FAILED not in info.tags:  # Else Claude gave no answer, and the trace says so from the start.
                    mlflow.set_trace_tag(info.trace_id, FAILED, new.why.value)
            elif all(each.name != DRAFT for each in info.assessments or []):
                owner = mlflow.entities.AssessmentSource(source_type="HUMAN", source_id="owner")
                mlflow.log_feedback(
                    trace_id=info.trace_id, name=DRAFT, value=new.value, rationale=new.how, source=owner
                )
        return True


def _searches(which: Which) -> list[str]:
    """The same as `Which.has`, for MLflow. It knows no "or". It gets the tags of a trace last, so if a send broke off, there is
    one without them, and nobody knows whose words it has."""
    match which.what:
        case What.CHAT:
            whose = [f"tags.chats LIKE '%{which.chat}%'", f"tags.chats = '{ALL}'"]
        case What.CONVERSATION:
            whose = [f"tags.kind = '{each}'" for each in CONVERSATION]
        case What.EVERYTHING:
            whose = [""]
    return [*whose, "tags.chats IS NULL"]


def _usage(tokens: Any) -> dict[str, int]:
    """In MLflow, the tokens in the cache are a part of the input."""
    read, written = tokens.get("cache_read_input_tokens", 0), tokens.get("cache_creation_input_tokens", 0)
    given, answered = tokens.get("input_tokens", 0) + read + written, tokens.get("output_tokens", 0)
    return {
        "input_tokens": given,
        "output_tokens": answered,
        "total_tokens": given + answered,
        "cache_read_input_tokens": read,
        "cache_creation_input_tokens": written,
    }
