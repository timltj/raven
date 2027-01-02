# Each image begins with the same Python. The digest fixes it, and Dependabot proposes a newer one.
FROM python:3.15.3-slim@sha256:0f67aa500f18586fe4e9bb124c4431661e28e5254fddab76027fc8b8fc751b8a AS base

# uv installs the libraries here, and only they go into the images. To delete uv in an image itself would save nothing,
# because the layer before would keep it.
FROM base AS uv
COPY --from=ghcr.io/astral-sh/uv:0.14.0@sha256:63f073253f2826c7776cfd6072c08003422c4ada0ed87c7edc734ad2358f2c7f /uv /usr/local/bin/uv
ENV UV_PYTHON_DOWNLOADS=never UV_LINK_MODE=copy UV_NO_CACHE=1
WORKDIR /app
COPY pyproject.toml uv.lock ./

# The bot doesn't get the Agent SDK, because that brings a whole engine for Claude.
FROM uv AS libraries
RUN uv sync --locked --no-dev --no-install-project

FROM uv AS agent-libraries
RUN uv sync --locked --only-group agent --no-install-project

# The import reads the chats as the agent does, so it needs both, and something of its own.
FROM uv AS import-libraries
RUN uv sync --locked --no-dev --group import --no-install-project

FROM base AS app
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=/app/src PATH=/app/.venv/bin:$PATH
WORKDIR /app
ARG RAVEN_UID=1000
# Nothing in the image can install a program.
RUN rm -rf /usr/local/bin/pip* /usr/local/lib/python3.15/site-packages/pip* /usr/local/lib/python3.15/ensurepip \
    && printf '%s\n' '#!/app/.venv/bin/python' 'from raven.cli import main' 'main()' > /usr/local/bin/raven \
    && chmod 755 /usr/local/bin/raven \
    && useradd --uid "$RAVEN_UID" owner && mkdir data me /settings && chown owner data /settings
COPY --from=libraries /app/.venv ./.venv
COPY src/raven ./src/raven
COPY src/raven_interface ./src/raven_interface
COPY examples ./examples
USER owner
CMD ["raven"]

# The import (`./raven import`) and the backup: the image of the app, and what only these two need. The app never runs from it.
FROM app AS import
COPY --from=import-libraries /app/.venv ./.venv
COPY src/raven_agent ./src/raven_agent
COPY src/raven_import ./src/raven_import
USER root
RUN mkdir agent && chown owner agent
USER owner
ENTRYPOINT ["python", "-m", "raven_import"]

# The agent. It has nothing of the bot, not even its code.
FROM base AS agent
# With poppler, Claude reads a long PDF page by page. ffmpeg makes pictures of a video. curl opens a site of the owner's list.
RUN apt-get update && apt-get install -y --no-install-recommends curl ffmpeg poppler-utils && rm -rf /var/lib/apt/lists/*
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=/app/src PATH=/app/.venv/bin:$PATH
WORKDIR /app
ARG RAVEN_UID=1000
RUN useradd --uid "$RAVEN_UID" owner && mkdir /raven && chown owner /raven
COPY --from=agent-libraries /app/.venv ./.venv
COPY src/raven_interface ./src/raven_interface
COPY src/raven_agent ./src/raven_agent
USER owner
CMD ["python", "-m", "raven_agent"]

# Not with RAVEN_TRACES=off. The version is the one of mlflow-skinny in pyproject.toml.
FROM ghcr.io/mlflow/mlflow:v3.19.0@sha256:a4d5f76fe30e96644497b5d9ec8956364b73f4a5e6164806df1536926437a056 AS mlflow
RUN useradd --uid 1000 owner && mkdir /traces && chown owner /traces
COPY src/raven/agent/traces/retention.py /raven/
USER owner

# Without a --target, it is the app.
FROM app
