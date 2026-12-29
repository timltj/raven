"""The traces of what Claude does, for the owner to look at in MLflow.

`trace.py` says what a trace is, and `traces.py` makes one of the end of some work. `to_mlflow.py` sends them, in a thread of
its own. `forgotten.py` notes what must go from them, and `trace_log.py` says in the log what became of that.
`clean_volume.py` runs in the container of MLflow, and nothing here imports it.
"""
