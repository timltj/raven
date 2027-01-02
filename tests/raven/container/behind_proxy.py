"""The real proxy in front of a made-up Claude API and made-up sites. Its files are the ones that the real check of the settings
writes, and nothing in them is different here: the made-up API has the name and a certificate of the real one."""

from ipaddress import ip_network
from pathlib import Path

from tests.conftest import ROOT
from tests.raven.container.account import UID
from tests.raven.container.certificates import certificates
from tests.raven.container.run import docker

SITES = "page.test, *.page.test"
# Public addresses that belong to nobody, because the proxy refuses a private one. Two tests at once need two of them, so
# each start of the agent takes a free one: see `locks.py`.
FOR_THE_PROXY = "203.0.113.0/24"
FOR_THE_AGENT = tuple(f"198.51.100.{start}/27" for start in range(0, 256, 32))
SERVICES = """
  check:
    volumes: ["{folder}/.env:/app/.env:ro", "{folder}/me:/app/me:ro"]
  proxy:
    user: "{uid}"
    volumes:
      - {certificates}/ca.pem:/etc/ssl/certs/ca-certificates.crt:ro
  api:
    image: {name}-agent:local
    container_name: {name}-api
    command: [python, -m, tests.raven.container.inside_agent_api]
    init: true
    volumes: ["{root}/tests:/made-up/tests:ro", "{certificates}:/certs:ro"]
    environment: {{PYTHONPATH: "/app/src:/made-up", PYTHONUNBUFFERED: "1"}}
    networks: {{internet: {{ipv4_address: {address}, aliases: [api.anthropic.com, page.test, www.page.test, other.test]}}}}
"""
NETWORK = """
  internet:
    internal: true
    ipam: {{config: [{{subnet: {network}}}]}}
"""


def address_of_the_api(network: str) -> str:
    return str(ip_network(network)[18])


class BehindProxy:
    """The containers of `compose.yaml` for an `.env` of a test, and the lines for the file that goes over it."""

    def __init__(self, folder: Path, name: str, network: str) -> None:
        folder.chmod(0o755)
        self.folder, self._name = folder, name
        (its := folder / "certificates").mkdir()
        its.chmod(0o755)
        certificates(its)
        self.certificates = its
        (folder / "me").mkdir()
        for each in ("voice", "facts"):
            (folder / f"me/{each}.md").write_text(f"<!-- MARK-NOTE -->\nMARK-{each.upper()}\n")
        files = {"folder": folder, "certificates": its, "root": ROOT}
        self.services = SERVICES.format(name=name, uid=UID, address=address_of_the_api(network), **files)
        self.network = NETWORK.format(network=network)

    def compose(self, *arguments: str) -> str:
        files = ("-f", str(ROOT / "docker/compose.yaml"), "-f", str(self.folder / "otherwise.yaml"))
        done = docker("compose", "-p", self._name, *files, *arguments)
        # It warns about a volume that it didn't make, such as after a restore that made its own.
        assert done.returncode == 0 and "was not created by" not in done.stderr, done.stderr[-3000:]
        assert "MADE-UP" not in done.stdout + done.stderr
        return done.stdout

    def check(self, settings: str) -> None:
        """As `./raven start` does it before all else. The containers get their parts of this `.env`."""
        env = self.folder / ".env"
        env.write_text(f"{settings}RAVEN_SITES={SITES}\n")
        env.chmod(0o600)
        assert self.compose("run", "--rm", "-T", "check") == "on\n"
