"""The container setup, as `docker compose config` reads it. That command only prints: it needs no running Docker."""

import json
import os
import re
import shutil
import subprocess
from pathlib import Path
from typing import Any

import pytest

from raven_agent.settings import NAMES, PREFIX

ROOT = Path(__file__).parents[3]
CONTAINER = "container"
# What the bot before this one has. Its data is the way back, so nothing here may have the same name.
ENVOY = r"envoyproxy/envoy:distroless-v1\.40\.2@sha256:[0-9a-f]{64}"  # A tag can move, and its digest can't.
# More than `raven check` lets through: nothing on the way may read a sign in a value.
HARD = {
    "RAVEN_LOGIN": "plan",
    "RAVEN_NAME": """O'Neill "$HOME" ${X} #1 \\ Зоя""",
    "RAVEN_PRONOUNS": "they/them",
    "RAVEN_TIME_ZONE": "America/Argentina/Buenos_Aires",
    "RAVEN_SITES": "example.org, *.example.com",
}
OF_THE_OLD_BOT = {"chat-assistant", "chat-assistant:local", "chat-assistant-data"}


@pytest.fixture
def config(tmp_path: Path) -> dict[str, Any]:
    return read(tmp_path)


def read(tmp_path: Path, *options: str, **settings: str) -> dict[str, Any]:
    if not shutil.which("docker"):
        pytest.skip("needs the docker program")
    shutil.copytree(ROOT / CONTAINER, tmp_path / CONTAINER)
    (tmp_path / ".env").write_text("RAVEN_TELEGRAM_TOKEN=12:MADE-UP\nCOMPOSE_PROJECT_NAME=another-app\n")
    env = {name: value for name, value in os.environ.items() if not name.startswith(("COMPOSE_", "RAVEN_"))}
    result = subprocess.run(
        ["docker", "compose", *options, "-f", f"{CONTAINER}/compose.yaml", "config", "--format", "json"],
        cwd=tmp_path,
        env=env | settings,
        capture_output=True,
        text=True,
        check=True,
    )
    assert "MADE-UP" not in result.stdout + result.stderr
    parsed: dict[str, Any] = json.loads(result.stdout)
    return parsed


def test_no_name_depends_on_the_folder_or_the_shell_and_none_is_one_of_the_old_bot(config: dict[str, Any]) -> None:
    services = config["services"]
    names = {each["container_name"] for each in services.values()}
    images = {each["image"] for each in services.values() if "build" in each}
    volumes = {volume["name"] for volume in config["volumes"].values()}
    assert config["name"] == services["bot"]["container_name"] == "raven"
    assert names == {"raven", "raven-agent", "raven-proxy"} and images == {"raven:local", "raven-agent:local"}
    assert volumes == {"raven-data", "raven-agent"}  # Without the profile, nothing of the traces is there.
    assert not (names | images | volumes) & OF_THE_OLD_BOT


def test_the_container_has_no_extra_rights(config: dict[str, Any]) -> None:
    service = config["services"]["bot"]
    assert service["read_only"] is True
    assert service["cap_drop"] == ["ALL"]
    assert service["security_opt"] == ["no-new-privileges:true"]
    assert int(service["mem_limit"]) == 512 * 1024**2
    assert service["pids_limit"] == 128
    assert not {"privileged", "cap_add", "ports", "devices", "environment", "network_mode", "pid"} & service.keys()


def test_the_container_can_change_nothing_on_the_host_and_never_gets_the_notes_or_git(
    config: dict[str, Any], tmp_path: Path
) -> None:
    service = config["services"]["bot"]
    mounts = {volume["target"]: (volume["source"], volume.get("read_only", False)) for volume in service["volumes"]}
    root = tmp_path.resolve()
    assert mounts == {
        "/app/.env": (str(root / ".env.bot"), True),  # Not the whole `.env`: that has the login of Claude.
        "/app/me": (str(root / "me"), True),
        "/app/data": ("data", False),
    }


def test_without_the_profile_there_is_no_mlflow(config: dict[str, Any]) -> None:
    assert config["services"].keys() == {"bot", "agent", "proxy"}


def test_mlflow_has_no_internet_no_port_and_nothing_of_the_app(tmp_path: Path) -> None:
    """All settings of both, so that nobody can add one without a look at this rule."""
    config = read(tmp_path, "--profile", "traces")
    mlflow, page = config["services"]["mlflow"], config["services"]["trace-page"]
    assert mlflow.pop("build")["target"] == "mlflow"
    [volume] = mlflow.pop("volumes")
    assert (volume["source"], volume["target"]) == ("traces", "/traces")
    assert config["volumes"]["traces"] == {"name": "raven-traces"}
    assert config["networks"]["traces"]["internal"] is True and mlflow.pop("networks").keys() == {"traces"}
    closed = {
        "profiles": ["traces"],
        "pull_policy": "never",
        "entrypoint": None,
        "restart": "unless-stopped",
        "read_only": True,
        "cap_drop": ["ALL"],
        "security_opt": ["no-new-privileges:true"],
        "logging": {"driver": "none"},
    }
    assert mlflow == {
        **closed,
        "image": "raven-mlflow:local",
        "container_name": "raven-mlflow",
        "command": [
            *("python", "/raven/clean_volume.py", "mlflow", "server", "--host=0.0.0.0", "--port=5000", "--workers=1"),
            *("--backend-store-uri=sqlite:////traces/mlflow.db", "--artifacts-destination=/traces/files"),
            "--allowed-hosts=localhost:*,127.0.0.1:*,mlflow:5000",
        ],
        "environment": {
            "MLFLOW_SERVER_ENABLE_JOB_EXECUTION": "false",
            "MLFLOW_DISABLE_TELEMETRY": "true",
            "DO_NOT_TRACK": "true",
            "SQLITE_TMPDIR": "/traces",
        },
        "tmpfs": ["/tmp:mode=1777"],
        "mem_limit": str(700 * 1024**2),
        "memswap_limit": str(700 * 1024**2),
        "pids_limit": 128,
    }
    [port] = page.pop("ports")
    assert (port["host_ip"], port["published"], port["target"]) == ("127.0.0.1", "5151", 5000)
    assert page.pop("networks").keys() == {"page", "traces"}
    [its] = page.pop("volumes")
    assert (its["source"], its["read_only"]) == (str(tmp_path.resolve() / "container/trace-page.yaml"), True)
    assert re.fullmatch(ENVOY, page.pop("image"))
    del closed["pull_policy"]  # It isn't built here.
    assert page == {
        **closed,
        "container_name": "raven-trace-page",
        "command": ["--config-path", "/etc/raven/envoy.yaml"],
        "user": "1000",
        "mem_limit": str(128 * 1024**2),
        "memswap_limit": str(128 * 1024**2),
        "pids_limit": 64,
    }


def test_the_agent_has_only_its_own_settings_and_the_messages(tmp_path: Path) -> None:
    """All of its settings, so that nobody can add one without a look at this rule."""
    config = read(tmp_path, **HARD, RAVEN_CLAUDE_TOKEN="MADE-UP")
    agent = config["services"]["agent"]
    assert agent.pop("build")["target"] == "agent"
    mounts = {volume["target"]: volume for volume in agent.pop("volumes")}
    assert mounts.keys() == {"/raven", "/chats"}
    assert mounts["/raven"]["source"] == "agent" and config["volumes"]["agent"] == {"name": "raven-agent"}
    chats = mounts["/chats"]
    assert (chats["source"], chats["read_only"], chats["volume"]["subpath"]) == ("data", True, "history")
    # Compose writes a dollar twice in this list, and gives the container one.
    assert {name: value.replace("$$", "$") for name, value in agent.pop("environment").items()} == HARD
    assert {*HARD} == {PREFIX + each for each in NAMES}
    assert agent.pop("networks").keys() == {"agent", "proxy"}
    assert agent == {
        "image": "raven-agent:local",
        "pull_policy": "never",
        "container_name": "raven-agent",
        "command": None,
        "entrypoint": None,
        "restart": "unless-stopped",
        "stop_signal": "SIGINT",
        "init": True,
        "read_only": True,
        "tmpfs": ["/tmp:mode=1777"],
        "cap_drop": ["ALL"],
        "security_opt": ["no-new-privileges:true"],
        "mem_limit": str(2 * 1024**3),
        "pids_limit": 512,
        "logging": {"driver": "json-file", "options": {"max-size": "10m", "max-file": "5"}},
    }


def test_the_agent_meets_only_the_bot_and_the_proxy_and_only_the_proxy_has_the_internet(tmp_path: Path) -> None:
    config = read(tmp_path, "--profile", "traces")
    who = {
        network: {name for name, service in config["services"].items() if network in (service.get("networks") or {})}
        for network in config["networks"]
    }
    assert who["default"] == {"bot"}
    assert who["agent"] == {"bot", "agent"} and who["proxy"] == {"agent", "proxy"} and who["internet"] == {"proxy"}
    for name in ("agent", "proxy"):
        network = config["networks"][name]
        assert network["internal"] is True and not network.get("enable_ipv6")
        assert network["driver_opts"] == {"com.docker.network.bridge.gateway_mode_ipv4": "isolated"}


def test_only_the_proxy_has_the_login_of_claude_and_it_has_nothing_else(tmp_path: Path) -> None:
    """All of its settings, so that nobody can add one without a look at this rule."""
    config = read(tmp_path, "--profile", "traces")
    has_it = [name for name, service in config["services"].items() if "/.env.proxy" in json.dumps(service)]
    assert has_it == ["proxy"]
    proxy = config["services"]["proxy"]
    mounts = {volume["target"]: (volume["source"], volume["read_only"]) for volume in proxy.pop("volumes")}
    root = tmp_path.resolve()
    assert mounts == {
        "/etc/raven/login": (str(root / ".env.proxy"), True),
        "/etc/raven/envoy.yaml": (str(root / ".env.proxy.yaml"), True),
        "/etc/raven/check.lua": (str(root / "container/check.lua"), True),
    }
    assert re.fullmatch(ENVOY, proxy.pop("image"))
    assert proxy.pop("networks").keys() == {"proxy", "internet"}
    assert proxy == {
        "container_name": "raven-proxy",
        "command": ["--config-path", "/etc/raven/envoy.yaml", "--log-level", "warn"],
        "entrypoint": None,
        "user": "1000",
        "restart": "unless-stopped",
        "read_only": True,
        "cap_drop": ["ALL"],
        "security_opt": ["no-new-privileges:true"],
        "mem_limit": str(512 * 1024**2),
        "memswap_limit": str(512 * 1024**2),
        "pids_limit": 64,
        "logging": {"driver": "json-file", "options": {"max-size": "10m", "max-file": "5"}},
    }


def test_mlflow_has_the_version_of_what_the_app_sends_with() -> None:
    image, project = (ROOT / CONTAINER / "Dockerfile").read_text(), (ROOT / "pyproject.toml").read_text()
    [version] = re.findall(r"FROM ghcr.io/mlflow/mlflow:v([\d.]+)@sha256:[0-9a-f]{64} AS mlflow\n", image)
    assert f'"mlflow-skinny=={version}",' in project


def test_docker_starts_the_bot_again_whenever_it_ends(config: dict[str, Any]) -> None:
    """A bot that hangs ends itself. See `HANGS_AFTER` in `cli.py`."""
    assert config["services"]["bot"]["restart"] == "unless-stopped"


def test_docker_keeps_50_mb_of_log(config: dict[str, Any]) -> None:
    service = config["services"]["bot"]
    assert service["logging"] == {"driver": "json-file", "options": {"max-size": "10m", "max-file": "5"}}


def test_the_image_gets_only_code_what_claude_is_told_and_the_example() -> None:
    ignore = (ROOT / CONTAINER / "Dockerfile.dockerignore").read_text().splitlines()
    rules = [line for line in ignore if line and not line.startswith("#")]
    assert rules == [
        "*",
        "!pyproject.toml",
        "!uv.lock",
        "!.env.sample",
        "!example/*.md",
        "!src/raven/**/*.py",
        "!src/raven_import/**/*.py",
        "!src/raven_interface/**/*.py",
        "!src/raven_agent/**/*.py",
        "!src/raven_agent/claude/**/*.md",
    ]
