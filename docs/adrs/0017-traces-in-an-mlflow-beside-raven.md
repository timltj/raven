# Traces in an MLflow beside Raven

When a draft is wrong, the log can't say why, because it has only codes. So Raven keeps traces: for each run, what Claude got, each step with its time, the summary of its thinking, the answer and the cost.

**MLflow shows them**, in a container of its own on the same computer. Phoenix couldn't read the detailed traces of Claude Code, and Langfuse needs six services and more memory than a small host has.

**The bot writes each trace itself**, from what the agent notes and gives back with the end of the work. So the agent has no way to MLflow. The bot uses `mlflow-skinny`, because `mlflow-tracing` recorded nothing in a test.

**No run waits for MLflow.** A thread of its own sends the traces. If MLflow is away, only those traces are missing.

**The page has no login**, so only the computer itself can open it, under `localhost`. The address of MLflow is no setting: a trace has the real text of chats, and that never goes to another server. MLflow has no way to the internet. Docker opens no port of such a container, so a second Envoy passes the page on. It isn't [the proxy of the agent](0022-a-standard-proxy-is-the-only-way-out.md), which has the login of Claude.

**It is on by default.** At first, it was off. But who wants to know why a draft was wrong needs the trace of a run that is over already, and MLflow is a part of how Raven is built. With the line `RAVEN_TRACES=off`, there are no containers and no traces. The real text of the chats then stays on the host a second time, for 30 days at most, so the setup guide says who can open the page.

**The price:** two more containers with up to 764 MB of memory, a large image of MLflow, and about 20 more packages in the image of the app. There is a database again, although only for traces: Raven keeps nothing there that it needs. Traces from made-up chats can be [copied to another MLflow](../../CONTRIBUTING.md#see-a-made-up-trace), but the app can't send any there.
