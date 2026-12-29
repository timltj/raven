"""The real proxy in front of a made-up Claude API and made-up sites. Its files are the ones that the real `./raven start`
writes, and nothing in them is different here: the made-up API has the name and a certificate of the real one."""

from ipaddress import ip_network
from pathlib import Path

from tests.conftest import ROOT
from tests.raven.container.account import UID
from tests.raven.container.certificates import certificates
from tests.raven.container.test_start_script import Host

SITES = "page.test, *.page.test"
# Public addresses that belong to nobody, because the proxy refuses a private one. Two tests at once need two of them, so
# each start of the agent takes a free one: see `alone.py`.
FOR_THE_PROXY = "203.0.113.0/24"
FOR_THE_AGENT = tuple(f"198.51.100.{start}/27" for start in range(0, 256, 32))
SERVICES = """
  proxy:
    container_name: {name}-proxy
    user: "{uid}"
    volumes:
      - {project}/.env.proxy:/etc/raven/login:ro
      - {project}/.env.proxy.yaml:/etc/raven/envoy.yaml:ro
      - {certificates}/ca.pem:/etc/ssl/certs/ca-certificates.crt:ro
  api:
    image: {name}-agent:test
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
    """What `./raven start` made of an `.env`, and the lines for a file of Compose."""

    def __init__(self, folder: Path, name: str, network: str) -> None:
        folder.chmod(0o755)
        (its_certificates := folder / "certificates").mkdir()
        its_certificates.chmod(0o755)
        certificates(its_certificates)
        (start := folder / "start").mkdir()
        self._host = Host(start, "/bin/sh")
        self.environment: dict[str, str] = {}
        self.certificates = its_certificates
        self.for_the_bot = self._host.project / ".env.bot"
        its = {"project": self._host.project, "certificates": its_certificates, "root": ROOT}
        self.services = SERVICES.format(name=name, uid=UID, address=address_of_the_api(network), **its)
        self.network = NETWORK.format(network=network)

    def start(self, settings: str) -> None:
        (self._host.project / ".env").write_text(f"{settings}RAVEN_SITES={SITES}\n")
        done = self._host.run("start")
        assert done.returncode == 0, done.stderr
        self.environment = self._host.environment()  # For Compose, which gives it to the agent.
