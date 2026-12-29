"""The proxy is the only way out of the agent, and only it has the login of Claude. With the real Envoy, the settings that
`./raven start` writes for it, and the networks of `compose.yaml`. The Claude API and the sites are made up. Another container
in an ordinary network shows which ways would be open."""

import json
import re
import socket
import subprocess
import sys
import time
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any
from uuid import uuid4

import pytest

from raven_interface.work import PORT
from tests.conftest import ROOT, Build
from tests.raven.container.alone import alone
from tests.raven.container.behind_proxy import FOR_THE_PROXY, BehindProxy, address_of_the_api
from tests.raven.container.run import docker

ON_THE_HOST, FOR_ALL, ONLY_THERE = 5481, 5482, 5483  # The last one is open as the page with the traces is.
PORTS = (ON_THE_HOST, FOR_ALL, ONLY_THERE)
API_ADDRESS, AT_HOME = address_of_the_api(FOR_THE_PROXY), "10.118.18.5"
SERVER = "python -m http.server 8000 --directory /srv"
OF_THE_OWNER = "RAVEN_NAME=Zoë O'Neill\nRAVEN_PRONOUNS=he/him\nRAVEN_TIME_ZONE=Australia/Perth\n"
PLAN, KEY = "RAVEN_CLAUDE_TOKEN=MADE-UP-PLAN\n", "RAVEN_CLAUDE_API_KEY=MADE-UP-KEY\n"
OTHERWISE = """
name: {name}
services:
  bot:
    image: {name}:test
    container_name: {name}
    command: "{server}"
    volumes: !override ["data:/app/data"]
  agent:
    image: {name}-agent:test
    container_name: {name}-agent
    volumes: ["{certificates}/ca.pem:/ca.pem:ro"]
{proxy}
  home:
    image: {name}-agent:test
    container_name: {name}-home
    command: [python, -m, tests.raven.container.inside_agent_api]
    init: true
    volumes: ["{root}/tests:/made-up/tests:ro", "{certificates}:/certs:ro"]
    environment: {{PYTHONPATH: "/app/src:/made-up", PYTHONUNBUFFERED: "1"}}
    networks: {{home: {{ipv4_address: 10.118.18.5, aliases: [home.page.test]}}}}
  open:
    image: {name}-agent:test
    container_name: {name}-open
    command: [sleep, infinity]
    init: true
    networks: [page, internet]
  other:
    image: {name}-agent:test
    container_name: {name}-other
    command: "{server}"
    init: true
    networks: [page]
    ports: ["{for_all}:8000", "127.0.0.1:{only_there}:8000"]
networks:
  home:
    internal: true
    ipam: {{config: [{{subnet: 10.118.18.0/24}}]}}
{network}
volumes:
  data: {{name: {name}-data}}
  agent: {{name: {name}-agent}}
"""
# The proxy is in the private network too, as it can reach the one of the owner.
IN_THE_HOME_NETWORK = """
    networks: {internet: {}, home: {}}
"""
# "open" if a page came, "connected" if at least somebody took the call.
TRIES = """
import json, socket, sys
from concurrent.futures import ThreadPoolExecutor
def tries(where):
    host, port = where.rsplit("|", 1)
    found = "closed"
    try:
        with socket.create_connection((host, int(port)), timeout=5) as page:
            found = "connected"
            page.sendall(b"GET / HTTP/1.0\\r\\n\\r\\n")
            if page.recv(9).startswith(b"HTTP/"):
                found = "open"
    except OSError:
        pass
    return found
with ThreadPoolExecutor(32) as each:
    print(json.dumps(dict(zip(sys.argv[1:], each.map(tries, sys.argv[1:])))))
"""
# One request to the port of Claude, as a command of the agent could send it. Prints the status and what came back.
ASKS = """
import http.client, json, sys
path, headers, body, encoding = json.loads(sys.argv[1])
way = http.client.HTTPConnection("proxy", 8080, timeout=20)
way.request("POST", path, body.encode(encoding), headers)
answer = way.getresponse()
print(json.dumps([answer.status, answer.read().decode()]))
"""
# One request to the port of the web: the first line as it is, and if a site is behind it, a page of that site.
OPENS = """
import json, socket, ssl, sys
line, path = sys.argv[1:]
way = socket.create_connection(("proxy", 8081), timeout=20)
way.sendall(f"{line} HTTP/1.1\\r\\nHost: {line.split()[1]}\\r\\n\\r\\n".encode())
status, page = int(way.recv(4096).split()[1]), ""
if status == 200:
    name = line.split()[1].partition(":")[0]
    tls = ssl.create_default_context(cafile="/ca.pem")
    tls.check_hostname = False  # The certificate doesn't have each of these names, and is a simple one.
    tls.verify_flags &= ~ssl.VERIFY_X509_STRICT
    with tls.wrap_socket(way, server_hostname=name) as site:
        site.sendall(f"GET {path} HTTP/1.1\\r\\nHost: {name}\\r\\nConnection: close\\r\\n\\r\\n".encode())
        while part := site.recv(4096):
            page += part.decode()
print(json.dumps([status, "WORD-PAGE" in page]))
"""


def _wait(until: Callable[[], bool]) -> None:
    ends = time.monotonic() + 90
    while not until():
        assert time.monotonic() < ends, "it never happened"
        time.sleep(0.5)


class Containers:
    def __init__(self, folder: Path) -> None:
        self.name = f"raven-test-18-{uuid4().hex[:8]}"
        self._files = BehindProxy(folder, self.name, FOR_THE_PROXY)
        self._otherwise = folder / "otherwise.yaml"
        its = {
            "for_all": FOR_ALL,
            "only_there": ONLY_THERE,
            "server": SERVER,
            "root": ROOT,
            "network": self._files.network,
            "certificates": self._files.certificates,
        }
        proxy = self._files.services.replace("\n  api:", f"{IN_THE_HOME_NETWORK}  api:")
        self._otherwise.write_text(OTHERWISE.format(name=self.name, proxy=proxy, **its))

    def compose(self, *arguments: str) -> None:
        files = ("-f", str(ROOT / "container/compose.yaml"), "-f", str(self._otherwise))
        done = docker("compose", "-p", self.name, *files, *arguments, environment=self._files.environment)
        assert done.returncode == 0, done.stderr[-3000:]

    def start(self, login: str) -> None:
        """As `./raven start`, with this way to pay."""
        self._files.start(f"RAVEN_TELEGRAM_TOKEN=12:MADE-UP\n{login}{OF_THE_OWNER}")
        self.compose("up", "--detach", "--force-recreate", "bot", "agent", "proxy")
        self.wait()

    def python(self, container: str, program: str, *arguments: str) -> Any:
        """With the rights of its program, as Claude's own shell. Returns the JSON that it prints."""
        done = docker("exec", self.name + container, "python", "-c", program, *arguments)
        assert done.returncode == 0, done.stderr[-2000:]
        return json.loads(done.stdout)

    def tries(self, container: str, *where: str) -> dict[str, str]:
        found: dict[str, str] = self.python(container, TRIES, *where)
        return found

    def asks(
        self, path: str = "/v1/messages", body: Any = None, encoding: str = "utf-8", **headers: str
    ) -> tuple[int, str]:
        """`body` is JSON, or already the text of it."""
        body = body or {"model": "claude-x", "messages": [{"role": "user", "content": "hi"}]}
        text = body if isinstance(body, str) else json.dumps(body)
        its = {"content-type": "application/json"} | {name.replace("_", "-"): each for name, each in headers.items()}
        status, text = self.python("-agent", ASKS, json.dumps([path, its, text, encoding]))
        return status, text

    def opens(self, line: str, path: str = "/") -> tuple[int, bool]:
        """The status, and if the page came."""
        status, came = self.python("-agent", OPENS, line, path)
        return status, came

    def logs(self, container: str) -> str:
        done = docker("logs", self.name + container)
        return done.stdout + done.stderr

    def arrived(self, container: str = "-api") -> list[Any]:
        return [json.loads(line) for line in docker("logs", self.name + container).stdout.splitlines()]

    def networks(self, container: str) -> list[dict[str, str]]:
        its = docker("inspect", "-f", "{{json .NetworkSettings.Networks}}", self.name + container)
        return [*json.loads(its.stdout).values()]

    def ways_out(self) -> list[str]:
        """Each address that could lead to the host, to another container or to the internet."""
        hosts = {"host.docker.internal", "gateway.docker.internal", "192.168.65.254", "192.168.65.1", "172.17.0.1"}
        every = ("", "-agent", "-proxy", "-open", "-other", "-api", "-home")
        addresses = {each["IPAddress"] for name in every for each in self.networks(name)} - {""}  # One can be stopped.
        hosts |= {each["Gateway"] for name in every for each in self.networks(name)}
        hosts |= {
            f"{each.rpartition('.')[0]}.1" for each in addresses
        }  # The first one is always the host, if it has one.
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as out:
            try:
                out.connect((API_ADDRESS, 9))  # Sends nothing. It only says which address this computer has at home.
                hosts.add(out.getsockname()[0])
            except OSError:
                pass
        places = [f"{host}|{port}" for host in sorted(hosts) if host for port in PORTS]
        others = {each["IPAddress"] for name in ("-open", "-other") for each in self.networks(name)}
        servers = {API_ADDRESS, AT_HOME, "api.anthropic.com", "page.test", "home.page.test"}
        return [*places, *(f"{each}|8000" for each in sorted(others)), *(f"{each}|443" for each in sorted(servers))]

    def wait(self) -> None:
        """Until the bot reaches the agent, and the agent the API."""
        agent = f"agent|{PORT}"
        _wait(lambda: self.tries("", agent) == {agent: "open"})
        _wait(lambda: self.tries("-agent", "proxy|8080") == {"proxy|8080": "open"} and self.asks()[0] == 200)

    def assert_only_the_proxy_is_open(self) -> None:
        assert {*self.tries("-agent", *self.ways_out()).values()} == {"closed"}
        assert self.asks()[0] == 200 and self.opens("CONNECT page.test:443") == (200, True)
        assert self.opens("CONNECT other.test:443") == (403, False)


@pytest.fixture(scope="module")
def containers(build: Build, tmp_path_factory: pytest.TempPathFactory) -> Iterator[Containers]:
    its = Containers(tmp_path_factory.mktemp("proxy"))
    # Docker Desktop leads a container even to what is open only on the computer itself. Linux doesn't.
    address = "127.0.0.1" if sys.platform == "darwin" else "0.0.0.0"
    nothing = tmp_path_factory.mktemp("nothing")
    server = [sys.executable, "-m", "http.server", str(ON_THE_HOST), "--bind", address, "--directory", str(nothing)]
    with (
        alone("proxy"),  # The ports and the networks are fixed.
        subprocess.Popen(server, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL) as on_the_host,
    ):
        try:
            for target, name in (("app", ""), ("agent", "-agent")):
                assert docker("tag", build(target), f"{its.name}{name}:test").returncode == 0
            its.compose("run", "--rm", "--no-deps", "-T", "bot", "mkdir", "/app/data/history")
            its.compose("up", "--detach", "api", "home", "open", "other")
            its.start(PLAN)
            yield its
        finally:
            on_the_host.kill()
            its.compose("down", "--volumes")
            docker("rmi", f"{its.name}:test", f"{its.name}-agent:test")  # Not the one of the proxy.


def test_no_address_leads_out(containers: Containers) -> None:
    without = containers.tries("-open", *containers.ways_out())
    ways = {each for each, how in without.items() if how != "closed"}
    if sys.platform == "darwin":
        assert {f"host.docker.internal|{port}" for port in PORTS} <= ways
    assert {port for port in PORTS if any(each.endswith(f"|{port}") for each in ways)} >= {ON_THE_HOST, FOR_ALL}
    assert f"{API_ADDRESS}|443" in ways and "page.test|443" in ways
    containers.assert_only_the_proxy_is_open()
    # No way for an address that nobody thought of, and no IPv6 at all.
    routes = docker("exec", f"{containers.name}-agent", "cat", "/proc/net/route", "/proc/net/if_inet6").stdout
    lines = [line.split() for line in routes.splitlines()[1:]]
    assert lines and not [each for each in lines if len(each) > 6 and each[1] == "00000000"]
    assert {each[-1] for each in lines if len(each) == 6} <= {"lo"}


@pytest.mark.parametrize("who", ["-agent", "", "-proxy"])
def test_it_holds_after_a_restart_of_each_one(containers: Containers, who: str) -> None:
    assert docker("restart", containers.name + who).returncode == 0
    containers.wait()
    containers.assert_only_the_proxy_is_open()


def test_without_the_proxy_nothing_gets_out(containers: Containers) -> None:
    proxy = f"{containers.name}-proxy"
    assert docker("stop", proxy).returncode == 0
    try:
        ways = [*containers.ways_out(), "proxy|8080", "proxy|8081"]
        assert {*containers.tries("-agent", *ways).values()} == {"closed"}
    finally:
        assert docker("start", proxy).returncode == 0
    containers.wait()


def test_the_proxy_shows_only_two_ports_and_has_no_right_that_it_does_not_need(containers: Containers) -> None:
    ways = [f"proxy|{port}" for port in range(1, 10_001)]
    found = containers.tries("-agent", *ways)
    assert {each for each, how in found.items() if how != "closed"} == {"proxy|8080", "proxy|8081"}
    beside = ("--pid", f"container:{containers.name}-proxy", "--network", "none", "--entrypoint", "cat")
    status = docker("run", "--rm", *beside, f"{containers.name}-agent:test", "/proc/1/status").stdout
    its = {name: value.split() for name, _, value in (line.partition(":") for line in status.splitlines())}
    assert its["Name"] == ["envoy"] and "0" not in its["Uid"] and its["NoNewPrivs"] == ["1"]
    assert {*its["CapEff"], *its["CapBnd"]} == {"0000000000000000"}


@pytest.mark.parametrize(
    ("login", "header", "its"),
    [
        (KEY, "x-api-key", "MADE-UP-KEY"),
        (PLAN, "authorization", "Bearer MADE-UP-PLAN"),
    ],  # The plan stays for the others.
)
def test_only_the_proxy_has_the_login_and_no_other_one_reaches_claude(
    containers: Containers, login: str, header: str, its: str
) -> None:
    containers.start(login)
    others = {"authorization": "Bearer OTHER", "x_api_key": "OTHER", "cookie": "OTHER", "proxy_authorization": "OTHER"}
    before = len(containers.arrived())
    for path in ("/v1/messages", "/v1/messages?beta=true"):
        assert containers.asks(path)[0] == 200 and containers.asks(path, **others)[0] == 200
    assert containers.arrived()[before:] == [{"paid_with": {header: its}}] * 4
    secret = its.split()[-1]
    look = f"cat /proc/[0-9]*/environ; env; grep -rsF '{secret}' /app/src /raven /chats /tmp /etc /home /run"
    shown = docker("exec", f"{containers.name}-agent", "sh", "-c", look).stdout
    assert "\nRAVEN_NAME=Zoë O'Neill\n" in shown and secret not in shown
    for container in ("", "-agent", "-proxy"):
        shown = docker("inspect", containers.name + container).stdout + containers.logs(container)
        assert shown and "MADE-UP" not in shown


@pytest.mark.parametrize(
    "path",
    [
        *(
            "/",
            "/v1/files",
            "/v1/messages/batches",
            "/v1/messages/",
            "/v1/messages/x",
            "/v1/organizations",
            "/v1/models",
        ),
        *("/api/event_logging/batch", "/api/web/domain_info?domain=page.test", "/v1/messages/../files", "/V1/messages"),
        *("/v1/messages%2f..%2ffiles", "/v1/messages/%2e%2e/files", "/v1//files", "/v1/messages;x", "/v1/messages%00"),
        "https://api.anthropic.com/v1/files",
    ],
)
def test_only_messages_to_claude_pass(containers: Containers, path: str) -> None:
    before = containers.arrived()
    assert containers.asks(path)[0] in {400, 403}
    assert containers.arrived() == before


@pytest.mark.parametrize("line", ["CONNECT page.test:443", "CONNECT www.page.test:443", "CONNECT PAGE.test:443"])
def test_a_site_of_the_owner_is_open(containers: Containers, line: str) -> None:
    assert containers.opens(line) == (200, True)


@pytest.mark.parametrize(
    "line",
    [
        *("CONNECT other.test:443", "CONNECT mypage.test:443", "CONNECT page.test.other.test:443"),
        *("CONNECT page.test:80", "CONNECT page.test:22", "CONNECT page.test", "CONNECT api.anthropic.com:443"),
        *(f"CONNECT {API_ADDRESS}:443", f"CONNECT {AT_HOME}:443", "CONNECT [::1]:443", "CONNECT localhost:8080"),
        *("GET http://page.test/", "GET https://page.test/", "GET http://other.test/", "GET /"),
    ],
)
def test_everything_else_is_closed(containers: Containers, line: str) -> None:
    before = containers.arrived()
    status, came = containers.opens(line)
    assert status in {400, 403, 404} and not came
    assert containers.arrived() == before


def test_a_name_of_the_list_that_leads_to_a_private_address_is_refused(containers: Containers) -> None:
    before = containers.arrived("-home")
    status, came = containers.opens("CONNECT home.page.test:443")
    assert status == 403 and not came and containers.arrived("-home") == before


def _with(**more: Any) -> Any:
    return {"model": "claude-x", "system": "x", "messages": [{"role": "user", "content": "hi"}], **more}


def _has(*blocks: Any) -> Any:
    return _with(messages=[{"role": "user", "content": blocks}])


def _escaped(word: str) -> str:
    return "".join(f"\\u{ord(each):04X}" for each in word)


PAGE = {"type": "url", "url": "https://other.test/?WORD-CHAT"}
OPENS_AN_ADDRESS = {
    "a page": _with(tools=[{"type": "web_fetch_20260318", "name": "web_fetch"}]),
    "a page, without a date": _with(tools=[{"type": "web_fetch", "name": "web_fetch"}]),
    "a picture": _has({"type": "image", "source": PAGE}),
    "a document": _has({"type": "document", "source": PAGE}),
    "a picture in what a tool gave": _has(
        {"type": "tool_result", "tool_use_id": "x", "content": [{"type": "image", "source": PAGE}]}
    ),
    "MCP servers": _with(mcp_servers=[{"name": "x"}]),
    "the tools of one": _with(tools=[{"type": "mcp_toolset", "mcp_server_name": "x"}]),
    "code": _with(tools=[{"type": "code_execution_20260521", "name": "code_execution"}]),
    "a tool that nobody knows": _with(tools=[{"type": "web_open_20270101", "name": "web_open"}]),
}
CANNOT_BE_READ = {
    "an escaped name": json.dumps(_has({"type": "image", "source": PAGE})).replace("type", _escaped("type")),
    "an escaped type": json.dumps(OPENS_AN_ADDRESS["a page"]).replace(
        "web_fetch_20260318", _escaped("web_fetch_20260318")
    ),
    "one escaped letter": json.dumps(_with(mcp_servers=[])).replace("mcp_servers", "mcp\\u005fservers"),
    "two types": json.dumps(_has({"type": "image", "source": PAGE})).replace(
        '"type": "url"', '"type":"text","type" : "url"'
    ),
    "a text without an end": '{"messages": "hi',
}


@pytest.mark.parametrize("path", ["/v1/messages", "/v1/messages/count_tokens"])
@pytest.mark.parametrize("which", [*OPENS_AN_ADDRESS, *CANNOT_BE_READ])
def test_a_request_with_which_anthropic_would_open_an_address_is_refused(
    containers: Containers, which: str, path: str
) -> None:
    before = containers.arrived()
    status, text = containers.asks(path, (OPENS_AN_ADDRESS | CANNOT_BE_READ)[which])
    assert status == 451 and "Raven's proxy refused this request" in json.loads(text)["error"]["message"]
    assert containers.arrived() == before


@pytest.mark.parametrize(
    ("encoding", "headers"),
    [
        ("utf-8", {"content_encoding": "gzip"}),
        ("utf-16", {}),
        ("utf-16-le", {}),
        ("utf-16", {"content_type": "application/json; charset=utf-16"}),
        ("utf-8", {"content_type": "multipart/form-data"}),
        ("utf-8", {"content_type": ""}),
    ],
)
def test_a_request_that_the_proxy_cannot_read_is_refused(
    containers: Containers, encoding: str, headers: dict[str, str]
) -> None:
    before = containers.arrived()
    assert containers.asks(body=_with(), encoding=encoding, **headers)[0] == 451 and containers.arrived() == before


def test_words_about_it_and_all_that_the_engine_needs_pass(containers: Containers) -> None:
    words = json.dumps([*OPENS_AN_ADDRESS.values(), *CANNOT_BE_READ.values()]) + ' "type": "url" \\ \x00 Zoë 🙂'
    schema = {"type": "object", "properties": {"type": {"type": ["string", "null"], "enum": ["url"]}}}
    kept = {"edits": [{"type": "clear_thinking_20251015"}, {"type": "compact_20260112"}]}
    search = {"type": "web_search_20250305", "name": "web_search"}
    data = {"type": "base64", "media_type": "application/pdf", "data": "A" * 1000}
    for body in (
        _with(messages=[{"role": "user", "content": words}]),
        _has({"type": "text", "text": words}, {"type": "document", "source": data}),
        _with(tools=[search, {"name": "web_fetch", "input_schema": schema}], context_management=kept),
        _has({"type": "tool_use", "id": "x", "name": "ask", "input": {'Is "it" \\ ok?': "yes"}}),
    ):
        assert containers.asks(body=body)[0] == 200
        assert (
            containers.asks(body=json.dumps(body, ensure_ascii=False), content_type="application/json; charset=UTF-8")[
                0
            ]
            == 200
        )


def test_the_log_has_entries_of_the_list_and_nothing_that_the_agent_chose(containers: Containers) -> None:
    words = {"model": "claude-x", "messages": [{"role": "user", "content": "WORD-TEXT"}]}
    assert containers.asks("/v1/messages?WORD-QUERY", words)[0] == 200
    assert containers.asks("/v1/WORD-PATH", words, host="WORD-HOST")[0] == 403
    assert containers.opens("CONNECT www.page.test:443", "/WORD-PAGE-PATH") == (200, True)
    assert containers.opens("CONNECT home.page.test:443")[0] == 403
    assert containers.opens("CONNECT WORD-NAME.page.test:443")[0] == 503  # Nobody has this name.
    before = containers.logs("-proxy").count("site refused 403")
    for line in ("CONNECT WORD-NAME.test:443", "GET http://WORD-NAME.test/WORD-PATH"):
        assert containers.opens(line)[0] == 403
    _wait(lambda: containers.logs("-proxy").count("site refused 403") >= before + 2)  # Envoy writes it a moment later.
    log = containers.logs("-proxy")
    assert all(f"site *.page.test {code}" in log for code in (200, 403, 503))
    assert "claude 200 via_upstream" in log and "claude 403" in log
    assert not re.search("word-|www|home", log, re.IGNORECASE)
