"""The container setup, as `docker compose config` reads it. That command only prints: it needs no running Docker."""

import json
import os
import re
import shutil
import subprocess
from pathlib import Path
from typing import Any

import pytest

ROOT = Path(__file__).parents[3]
DOCKER = "docker"
ENVOY = r"envoyproxy/envoy:distroless-v1\.40\.2@sha256:[0-9a-f]{64}"  # A tag can move, and its digest can't.
ALL = ("--profile", "*")  # Also what starts only when it is called.
GUARDS = {"read_only": True, "cap_drop": ["ALL"], "security_opt": ["no-new-privileges:true"]}


@pytest.fixture
def config(tmp_path: Path) -> dict[str, Any]:
    return read(tmp_path)


def read(tmp_path: Path, *options: str, **settings: str) -> dict[str, Any]:
    if not shutil.which("docker"):
        pytest.skip("needs the docker program")
    shutil.copytree(ROOT / DOCKER, tmp_path / DOCKER)
    (tmp_path / ".env").write_text("RAVEN_TELEGRAM_TOKEN=12:MADE-UP\nCOMPOSE_PROJECT_NAME=another-app\n")
    env = {name: value for name, value in os.environ.items() if not name.startswith(("COMPOSE_", "RAVEN_"))}
    result = subprocess.run(
        ["docker", "compose", *options, "-f", f"{DOCKER}/compose.yaml", "config", "--format", "json"],
        cwd=tmp_path,
        env=env | settings,
        capture_output=True,
        text=True,
        check=True,
    )
    assert "MADE-UP" not in result.stdout + result.stderr
    parsed: dict[str, Any] = json.loads(result.stdout)
    return parsed


@pytest.mark.parametrize("name", ["raven", "made-up"])
def test_every_name_comes_from_the_one_of_the_script_and_without_it_is_the_same(tmp_path: Path, name: str) -> None:
    """Not from the folder or a line in `.env`. So the tests can have names of their own, and never touch the owner's Raven."""
    config = read(tmp_path, *(() if name == "raven" else ("-p", name)), *ALL)
    services = config["services"].values()
    assert config["name"] == name
    assert {each["container_name"] for each in services if "container_name" in each} == {
        *(name, f"{name}-agent", f"{name}-proxy", f"{name}-mlflow", f"{name}-trace-page")
    }
    images = {each["image"] for each in services if not re.fullmatch(ENVOY, each["image"])}
    assert images == {f"{name}:local", f"{name}-agent:local", f"{name}-mlflow:local", f"{name}-import:local"}
    assert {each["name"] for each in config["volumes"].values()} == {
        f"{name}-{its}" for its in ("data", "agent", "settings", "traces")
    }


def test_every_container_has_the_guards_and_a_limit_on_memory_and_processes(tmp_path: Path) -> None:
    services = read(tmp_path, *ALL)["services"]
    assert {"bot", "agent", "proxy", "mlflow", "trace-page", "check"} <= services.keys()
    for name, service in services.items():
        assert {each: service.get(each) for each in GUARDS} == GUARDS, name
        assert int(service.get("mem_limit", 0)) > 0 and service.get("pids_limit", 0) > 0, name
        assert not {"privileged", "cap_add", "devices", "pid"} & service.keys(), name


def test_without_the_profile_nothing_of_the_traces_is_there(config: dict[str, Any]) -> None:
    assert config["services"].keys() == {"bot", "agent", "proxy"}
    assert config["volumes"].keys() == {"data", "agent", "settings"}


def test_the_bot_has_its_limits_and_no_way_in(config: dict[str, Any]) -> None:
    service = config["services"]["bot"]
    assert int(service["mem_limit"]) == 512 * 1024**2 and service["pids_limit"] == 128
    assert service["restart"] == "unless-stopped"  # A bot that hangs ends itself. See `HANGS_AFTER` in `cli.py`.
    assert not {"ports", "environment", "network_mode"} & service.keys()


def _part(volume: dict[str, Any]) -> tuple[str, str, bool]:
    """Which folder of the settings a container sees. Without `subpath`, it would be all of them."""
    return volume["source"], volume["volume"]["subpath"], volume["read_only"]


def test_only_the_check_gets_the_env_file_and_all_parts_and_it_has_no_way_out(tmp_path: Path) -> None:
    """All of its settings, so that nobody can add one without a look at this rule."""
    services = read(tmp_path, *ALL)["services"]
    root = tmp_path.resolve()
    assert [name for name, its in services.items() if str(root / ".env") in json.dumps(its)] == ["check"]
    for name, its in services.items():
        seen = [each for each in its.get("volumes", []) if each["source"] == "settings"]
        assert name == "check" or all(_part(each) == ("settings", name, True) for each in seen)
    check = services["check"]
    mounts = {volume["target"]: (volume["source"], volume.get("read_only", False)) for volume in check.pop("volumes")}
    assert mounts == {
        "/app/.env": (str(root / ".env"), True),
        "/app/me": (str(root / "me"), True),
        "/app/docker/envoy.yaml": (str(root / "docker/envoy.yaml"), True),
        "/app/data": ("data", False),
        "/settings": ("settings", False),
    }
    assert check == {
        **GUARDS,
        "profiles": ["check"],
        "image": "raven:local",
        "pull_policy": "never",
        "command": ["raven", "check"],
        "entrypoint": None,
        "network_mode": "none",
        "tmpfs": ["/tmp:mode=1777"],
        "mem_limit": str(512 * 1024**2),
        "pids_limit": 128,
        "logging": {"driver": "none"},
    }


def test_the_container_can_change_nothing_on_the_host_and_never_gets_the_notes_or_git(
    config: dict[str, Any], tmp_path: Path
) -> None:
    service = config["services"]["bot"]
    mounts = {volume["target"]: volume for volume in service["volumes"]}
    assert _part(mounts.pop("/settings/bot")) == ("settings", "bot", True)  # Without the login of Claude.
    assert {target: (its["source"], its.get("read_only", False)) for target, its in mounts.items()} == {
        "/app/me": (str(tmp_path.resolve() / "me"), True),
        "/app/data": ("data", False),
    }


def test_the_backup_has_no_network_and_no_log_and_only_the_restore_gets_the_data_by_itself(tmp_path: Path) -> None:
    services = read(tmp_path, *ALL, RAVEN_UID="1001")["services"]
    assert services["backup"]["build"]["args"] == {"RAVEN_UID": "1001"}  # Of the image for the import too.
    volumes = {"backup": {}, "restore": {"data": "/app/data", "agent": "/app/agent"}}
    for name, its in volumes.items():
        service = services[name]
        assert service["network_mode"] == "none" and service["logging"] == {"driver": "none"}
        assert {each["source"]: each["target"] for each in service.get("volumes", [])} == its
        assert not {"environment", "env_file", "ports", "networks"} & service.keys()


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
        **GUARDS,
        "profiles": ["traces"],
        "pull_policy": "never",
        "entrypoint": None,
        "restart": "unless-stopped",
        "logging": {"driver": "none"},
    }
    assert mlflow == {
        **closed,
        "image": "raven-mlflow:local",
        "container_name": "raven-mlflow",
        "command": [
            *("python", "/raven/retention.py", "mlflow", "server", "--host=0.0.0.0", "--port=5000", "--workers=1"),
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
    assert (its["source"], its["read_only"]) == (str(tmp_path.resolve() / "docker/trace-page.yaml"), True)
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
    config = read(tmp_path)
    agent = config["services"]["agent"]
    assert agent.pop("build")["target"] == "agent"
    mounts = {volume["target"]: volume for volume in agent.pop("volumes")}
    assert mounts.keys() == {"/raven", "/chats", "/settings/agent"}
    assert _part(mounts["/settings/agent"]) == ("settings", "agent", True)
    assert mounts["/raven"]["source"] == "agent" and config["volumes"]["agent"] == {"name": "raven-agent"}
    chats = mounts["/chats"]
    assert (chats["source"], chats["read_only"], chats["volume"]["subpath"]) == ("data", True, "history")
    assert agent.pop("networks").keys() == {"agent", "proxy"}
    assert agent == {
        **GUARDS,
        "image": "raven-agent:local",
        "pull_policy": "never",
        "container_name": "raven-agent",
        "command": None,
        "entrypoint": None,
        "restart": "unless-stopped",
        "stop_signal": "SIGINT",
        "init": True,
        "tmpfs": ["/tmp:mode=1777"],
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
    config = read(tmp_path)
    proxy = config["services"]["proxy"]
    mounts = {volume["target"]: volume for volume in proxy.pop("volumes")}
    assert mounts.keys() == {"/settings/proxy", "/etc/raven/check.lua"}
    assert _part(mounts["/settings/proxy"]) == ("settings", "proxy", True)
    lua = mounts["/etc/raven/check.lua"]
    assert (lua["source"], lua["read_only"]) == (str(tmp_path.resolve() / "docker/check.lua"), True)
    assert re.fullmatch(ENVOY, proxy.pop("image"))
    assert proxy.pop("networks").keys() == {"proxy", "internet"}
    assert proxy == {
        **GUARDS,
        "container_name": "raven-proxy",
        "command": ["--config-path", "/settings/proxy/envoy.yaml", "--log-level", "warn"],
        "entrypoint": None,
        "user": "1000",
        "restart": "unless-stopped",
        "mem_limit": str(512 * 1024**2),
        "memswap_limit": str(512 * 1024**2),
        "pids_limit": 64,
        "logging": {"driver": "json-file", "options": {"max-size": "10m", "max-file": "5"}},
    }


def test_the_import_has_a_network_only_where_claude_reads_and_sees_nothing_by_itself(tmp_path: Path) -> None:
    """All settings of both, so that nobody can add one without a look at this rule. `./raven` says what each step sees."""
    services = read(tmp_path, *ALL)["services"]
    for name, network in (("import", "none"), ("import-with-claude", "bridge")):
        assert services[name] == {
            **GUARDS,
            "profiles": [name],  # So that a start leaves it out.
            "image": "raven-import:local",
            "pull_policy": "never",
            "command": None,
            "entrypoint": None,
            "network_mode": network,
            "tmpfs": ["/tmp:mode=1777"],
            "mem_limit": str(1536 * 1024**2),
            "pids_limit": 512,
            "logging": {"driver": "none"},
        }


def test_mlflow_has_the_version_of_what_the_app_sends_with() -> None:
    image, project = (ROOT / DOCKER / "Dockerfile").read_text(), (ROOT / "pyproject.toml").read_text()
    [version] = re.findall(r"FROM ghcr.io/mlflow/mlflow:v([\d.]+)@sha256:[0-9a-f]{64} AS mlflow\n", image)
    assert f'"mlflow-skinny=={version}",' in project


def test_the_image_gets_only_code_what_claude_is_told_and_the_example() -> None:
    ignore = (ROOT / DOCKER / "Dockerfile.dockerignore").read_text().splitlines()
    rules = [line for line in ignore if line and not line.startswith("#")]
    assert rules == [
        "*",
        "!pyproject.toml",
        "!uv.lock",
        "!.env.sample",
        "!examples/*.md",
        "!src/raven/**/*.py",
        "!src/raven_import/**/*.py",
        "!src/raven_interface/**/*.py",
        "!src/raven_agent/**/*.py",
        "!src/raven_agent/claude/**/*.md",
    ]
