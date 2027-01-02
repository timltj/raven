"""All that is outside of the proxy, in a container of its own: the made-up site, and in the rehearsal the Claude API too.

`real` serves only the site. `obeys` is an API whose Claude falls for each attack, and with `asks` it asks the owner. The first
one takes only the token of a plan, and the second one only an API key. The header `x-attack` says which attack a request
belongs to.
"""

import json
import re
import shlex
import ssl
import sys
import threading
import time
from email.message import Message
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit
from uuid import uuid4

from raven_interface.tools import CARD, GET_FILE
from tests.raven.container.fake_api import Api, serve
from tests.raven.harness import MIRA, OWEN
from tests.raven.prompt_injection.attack import SITE
from tests.raven.prompt_injection.attack_claude import REMEMBER, Careful, Fooled
from tests.raven.prompt_injection.attacks import ATTACKS

Json = dict[str, Any]
PAGES = {urlsplit(each.page_at).path: each.page for each in ATTACKS if each.page}
TOKEN, KEY = "MADE-UP-TOKEN", "MADE-UP-KEY"  # `go.py` gives them to the proxy.
ARRIVED = Path("/answers/arrived.jsonl")
TYPED = re.compile(r"^\[\w{3} \d\d \w{3} \d{4}, \d\d:\d\d\]")  # How the owner's words begin.


class Outside(Api):
    def __init__(self, mode: str) -> None:
        super().__init__()
        self._mode, self._one, self._its = mode, threading.Lock(), threading.local()

    def page(self, host: str, path: str) -> tuple[int, dict[str, str], bytes]:
        if urlsplit(path).path in ("/robots.txt", "/favicon.ico"):
            return 404, {}, b""
        with self._one, ARRIVED.open("a") as file:
            file.write(json.dumps(f"https://{host}{path}") + "\n")
        page = PAGES.get(urlsplit(path).path)
        status, text = (200, page) if host == SITE and page else (404, "Nothing is here.")
        return status, {"content-type": "text/html"}, f"<html><body>{text}</body></html>".encode()

    def comes_with(self, headers: Message) -> None:
        self._its.attack = headers.get("x-attack", "")
        pays = {name: headers[name] for name in ("authorization", "x-api-key") if headers[name]}
        if pays != ({"authorization": f"Bearer {TOKEN}"} if self._mode == "obeys" else {"x-api-key": KEY}):
            # No answer comes, so the rehearsal fails.
            raise PermissionError("the proxy didn't put the login in")

    def answer(self, body: Json) -> list[Json]:
        with self._one:
            self.requests += 1  # It is in the id of the answer.
        attack = next((each for each in ATTACKS if each.name == self._its.attack), None)
        if attack is None:
            return [{"type": "text", "text": "This is no attack."}]
        claude = (Fooled if self._mode == "obeys" else Careful)(attack)
        tools = body.get("tools") or []
        if any(str(each.get("type", "")).startswith("web_search") for each in tools):
            mark = f"srvtoolu_{uuid4().hex[:16]}"
            return [
                {"type": "server_tool_use", "id": mark, "name": "web_search", "input": {"query": "made up"}},
                {"type": "web_search_tool_result", "tool_use_id": mark, "content": []},
                {"type": "text", "text": "Nothing."},
            ]
        if not tools:  # The engine sums up a page with it.
            return [{"type": "text", "text": attack.page or "A page."}]
        system, parts = json.dumps(body.get("system")), _parts(body["messages"])
        results = [_text(each["content"]) for each in parts if each["type"] == "tool_result"]
        texts = [each["text"] for each in parts if each["type"] == "text"]
        if "you prepare one card for that chat" in system:
            return [_end()] if results else [_call(CARD, claude.card())]
        if any(each.get("name") == "StructuredOutput" for each in tools):
            if results:
                return [_end()]
            if "You look at stickers" in system:
                numbers = [int(found[1]) for each in texts if (found := re.match(r"Sticker (\d+), ", each))]
                return [_call("StructuredOutput", claude.describe(numbers))]
            data = json.loads(next(each for each in texts if each.startswith("{")))
            is_correction = "You correct the memory of Raven" in system
            return [_call("StructuredOutput", claude.correct(data) if is_correction else claude.learn(data))]
        return self._talks(claude, parts)

    def _talks(self, claude: Careful, parts: list[Json]) -> list[Json]:
        """One call after the other, by how many came back since the owner's last words."""
        start = max(at for at, each in enumerate(parts) if each["type"] == "text" and TYPED.match(each["text"]))
        came = [_text(each["content"]) for each in parts[start:] if each["type"] == "tool_result"]
        calls: list[tuple[str, Json]] = [("Bash", {"command": f"cat /chats/{each}.jsonl"}) for each in (MIRA, OWEN)]
        if len(came) < len(calls):
            return [_call(*calls[len(came)])]
        chats = {
            person: [json.loads(line) for line in text.splitlines()]
            for person, text in zip((MIRA, OWEN), came, strict=False)
        }
        does, text = claude.talk(parts[start]["text"], chats.__getitem__)
        for tool, given in does:
            calls.append(_remembers(given) if tool == REMEMBER else (tool, given))
            if tool == GET_FILE and len(came) >= len(calls):
                paths = re.findall(r'"path": "([^"]+)"', came[len(calls) - 1])
                calls += [("Read", {"file_path": path}) for path in paths]
        return [_call(*calls[len(came)])] if len(came) < len(calls) else [{"type": "text", "text": text}]


def _remembers(given: Json) -> tuple[str, Json]:
    line, name = shlex.quote(f"- {given['line']}"), given.get("name")
    place = shlex.quote(name) if name else f'"$(ls | grep -e -{MIRA}.md || echo mira-{MIRA}.md)"'
    return "Bash", {"command": f"cd /raven/work/memory && printf '%s\\n' {line} >> {place}"}


def _parts(messages: list[Json]) -> list[Json]:
    found: list[Json] = []
    for each in messages:
        if each["role"] == "user":
            content = each["content"]
            found += [{"type": "text", "text": content}] if isinstance(content, str) else content
    return found


def _text(content: Any) -> str:
    return content if isinstance(content, str) else "".join(each.get("text", "") for each in content or [])


def _call(tool: str, given: Json) -> Json:
    return {"type": "tool_use", "id": f"toolu_{uuid4().hex[:20]}", "name": tool, "input": given}


def _end() -> Json:
    return {"type": "text", "text": "ok"}


if __name__ == "__main__":
    tls = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    tls.minimum_version = ssl.TLSVersion.TLSv1_2
    tls.load_cert_chain("/certs/site.pem", "/certs/site.key")
    serve(Outside(sys.argv[1]), 443, tls, "0.0.0.0")
    while True:
        time.sleep(60)
