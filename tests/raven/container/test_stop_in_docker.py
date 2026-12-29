"""The app ends at once and in order when Docker stops it, as `./raven stop` does. With the real image and the settings
of the real `compose.yaml`, but without a network."""

import json
import os
import subprocess
import time
from pathlib import Path
from uuid import uuid4

from tests.conftest import ROOT
from tests.raven.container.run import docker


def test_a_stop_ends_the_app_quickly_and_in_order(image: str, tmp_path: Path) -> None:
    env = {name: value for name, value in os.environ.items() if not name.startswith(("COMPOSE_", "RAVEN_"))}
    read = ["docker", "compose", "-f", "container/compose.yaml", "config", "--no-env-resolution", "--format", "json"]
    config = json.loads(subprocess.run(read, cwd=ROOT, env=env, capture_output=True, check=True).stdout)
    service, name = config["services"]["bot"], f"raven-test-11-{uuid4()}"
    del service["build"]
    (mine := tmp_path / "me").mkdir()
    for text in ("voice.md", "facts.md"):
        (mine / text).write_text("MADE-UP\n")
    settings = {"TELEGRAM_TOKEN": "12:MADE-UP", "NAME": "Theo", "PRONOUNS": "he/him", "TIME_ZONE": "Europe/Berlin"}
    (tmp_path / ".env").write_text("".join(f"RAVEN_{each}={value}\n" for each, value in settings.items()))
    (tmp_path / ".env").chmod(0o600)
    # Nothing of the real app: another name, no network, and all of its folders are made up.
    service |= {"image": image, "container_name": name, "network_mode": "none", "restart": "no"}
    service["volumes"] = [f"{tmp_path / '.env'}:/app/.env:ro", f"{mine}:/app/me:ro"]
    service["tmpfs"] = [*service["tmpfs"], "/app/data:mode=1777"]
    service.pop("networks", None)
    file = tmp_path / "compose.json"
    file.write_text(json.dumps({"name": name, "services": {"bot": service}}))
    try:
        started = docker("compose", "-p", name, "-f", str(file), "up", "-d")
        assert started.returncode == 0, started.stderr[-3000:]
        for _ in range(100):
            if "telegram_fails" in (log := docker("logs", name).stdout):
                break
            time.sleep(0.2)
        assert "telegram_fails" in log, docker("logs", name).stderr[-2000:]
        began = time.monotonic()
        assert docker("stop", name).returncode == 0
        assert time.monotonic() - began < 5  # After 10 seconds, Docker would kill it.
        assert "app_stopped" in docker("logs", name).stdout.splitlines()[-1]
        assert docker("inspect", "-f", "{{.State.ExitCode}}", name).stdout.strip() == "0"
    finally:
        docker("compose", "-p", name, "-f", str(file), "down", "-v", "-t", "0")
