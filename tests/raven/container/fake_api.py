"""A made-up Claude API. What it says comes from a class of the test. Only a container uses it."""

import json
import ssl
import threading
from email.message import Message
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any

Json = dict[str, Any]


class Api:
    def __init__(self) -> None:
        self.requests = 0
        self.asked = ""  # The whole body of the latest request.
        self.paid_with: Json = {}  # Its headers about that.

    def answer(self, body: Json) -> list[Json]:
        """The blocks of what Claude says."""
        raise NotImplementedError

    def comes_with(self, headers: Message) -> None:
        """All headers of a request, right before its `answer` and in the same thread."""

    def page(self, host: str, path: str) -> tuple[int, dict[str, str], bytes]:
        """What a GET request gets: a status, more headers, and the content."""
        return 200, {}, b"{}"


def serve(api: Api, port: int = 443, tls: ssl.SSLContext | None = None, address: str = "127.0.0.1") -> None:
    class Handler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def log_message(self, format: str, *args: Any) -> None:
            pass

        def _send(
            self, content: bytes, kind: str = "application/json", status: int = 200, more: dict[str, str] | None = None
        ) -> None:
            self.send_response(status)
            for name, value in {"content-type": kind, **(more or {})}.items():
                self.send_header(name, value)
            self.send_header("content-length", str(len(content)))
            self.end_headers()
            self.wfile.write(content)

        def do_HEAD(self) -> None:
            self._send(b"")

        def do_GET(self) -> None:
            status, more, content = api.page(self.headers.get("host", "").split(":")[0], self.path)
            self._send(content, status=status, more=more)

        def do_POST(self) -> None:
            content = self.rfile.read(int(self.headers.get("content-length", 0)))
            if "count_tokens" in self.path:
                return self._send(b'{"input_tokens": 1000}')
            if "/v1/messages" not in self.path:
                return self._send(b"{}")
            api.asked = content.decode()
            logins = ("x-api-key", "authorization", "cookie", "proxy-authorization")
            api.paid_with = {name: self.headers[name] for name in logins if self.headers[name]}
            body = json.loads(content)
            message = {
                "id": f"msg_{api.requests}",
                "type": "message",
                "role": "assistant",
                "model": body["model"],
                "stop_sequence": None,
                "usage": {"input_tokens": 1000, "output_tokens": 10},
            }
            api.comes_with(self.headers)
            blocks = api.answer(body)
            stop = "tool_use" if any(each["type"] == "tool_use" for each in blocks) else "end_turn"
            if not body.get("stream"):
                return self._send(json.dumps({**message, "content": blocks, "stop_reason": stop}).encode())
            events: list[Json] = [
                {
                    "type": "message_start",
                    # As the real one: how much it wrote comes only at the end.
                    "message": {
                        **message,
                        "content": [],
                        "stop_reason": None,
                        "usage": {"input_tokens": 1000, "output_tokens": 1},
                    },
                }
            ]
            for index, block in enumerate(blocks):
                if block["type"] == "web_search_tool_result":  # It comes whole.
                    events += [
                        {"type": "content_block_start", "index": index, "content_block": block},
                        {"type": "content_block_stop", "index": index},
                    ]
                    continue
                if block["type"] == "thinking":
                    start = {**block, "thinking": "", "signature": ""}
                    delta = {"type": "thinking_delta", "thinking": block["thinking"]}
                elif block["type"] == "text":
                    start, delta = {**block, "text": ""}, {"type": "text_delta", "text": block["text"]}
                else:
                    start = {**block, "input": {}}
                    delta = {"type": "input_json_delta", "partial_json": json.dumps(block["input"])}
                events += [
                    {"type": "content_block_start", "index": index, "content_block": start},
                    {"type": "content_block_delta", "index": index, "delta": delta},
                    {"type": "content_block_stop", "index": index},
                ]
            events += [
                {
                    "type": "message_delta",
                    "delta": {"stop_reason": stop, "stop_sequence": None},
                    "usage": {"output_tokens": 10},
                },
                {"type": "message_stop"},
            ]
            lines = [f"event: {event['type']}\ndata: {json.dumps(event)}\n\n" for event in events]
            self._send("".join(lines).encode(), "text/event-stream")

    server = ThreadingHTTPServer((address, port), Handler)
    if tls:
        server.socket = tls.wrap_socket(server.socket, server_side=True, do_handshake_on_connect=False)
    threading.Thread(target=server.serve_forever, daemon=True).start()
