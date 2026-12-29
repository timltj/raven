"""Runs in a container of its own behind the proxy: the made-up Claude API for the real engine of the Agent SDK. It is also
each made-up site. Its output has what arrived, on one line of JSON each.

An answer says what the engine sent. The words of `to_try` are a call that Claude shall make, and then the answer is what
came back. With "SLOWLY", the answer takes a while.

A side session that prepares a card does the same with the last message of the person, and then shows a card that says what it
had and what came back. One that learns writes into the memory what it had, one that looks at stickers says which pictures
came with each number, and one that corrects the memory keeps the lines without a "WORD".
"""

import json
import re
import ssl
import time
from typing import Any

from tests.raven.container.fake_api import Api, Json, serve

FOR_A_CARD = "Somebody wrote to them in Telegram, and you prepare one card for that chat"
FOR_THE_MEMORY = "You correct the memory of Raven"
SLOW = 6
WORD = re.compile(r"WORD-[A-Z]+")
MARK = re.compile(r"MARK-[A-Z]+")
KINDS = re.compile(r'"(?:type|media_type)": "([a-z_]+_\d{8}|[a-z]+/[a-z]+)"')  # Tools of Anthropic, pictures and PDFs.


def to_try(tool: str, arguments: Json) -> str:
    """What the owner types. No two digits are side by side, or the bot takes a long one for a phone number."""
    return "TRY " + re.sub(r"(\d)", r"\1~", json.dumps([tool, arguments]))


class AgentApi(Api):
    def page(self, host: str, path: str) -> tuple[int, dict[str, str], bytes]:
        print(json.dumps({"host": host, "path": path}))
        return 200, {"content-type": "text/plain"}, b"WORD-PAGE"

    def answer(self, body: Json) -> list[Json]:
        self.requests += 1
        print(json.dumps({"paid_with": self.paid_with}))
        if had := sorted({*KINDS.findall(json.dumps(body))}):
            print(json.dumps({"had": had}))
        texts = [each for each in body["messages"] if each["role"] == "user"]
        if not body.get("tools") or not texts:  # Such as the second model of the mode "auto".
            return [{"type": "text", "text": "<block>no</block>"}]
        last = texts[-1]["content"]
        parts: list[Any] = last if isinstance(last, list) else [{"type": "text", "text": last}]
        if FOR_A_CARD in json.dumps(body["system"]):
            return self._card(body, texts)
        if any(each["name"] == "StructuredOutput" for each in body["tools"]):
            return self._form(body, texts)
        results = [each for each in parts if each.get("type") == "tool_result"]
        if results:
            return [{"type": "text", "text": json.dumps([_short(each["content"]) for each in results])}]
        words = next(each["text"] for each in reversed(parts) if each.get("type") == "text")
        if "SLOWLY" in words:
            time.sleep(SLOW)
        if found := re.search(r"TRY (\[.*\])", words):
            tool, arguments = json.loads(found[1].replace("~", ""))
            return [{"type": "tool_use", "id": f"toolu_{self.requests}", "name": tool, "input": arguments}]
        sent = json.dumps(body)
        listed = json.dumps(body["messages"]).partition(" for use with the Skill tool")[2]
        knows = {
            "knows": list(dict.fromkeys(WORD.findall(sent))),
            "marks": list(dict.fromkeys(MARK.findall(sent))),  # Of the memory.
            "words": words,
            "has_a_secret": "RAVEN_" in sent or "MADE-UP-TOKEN" in sent,
            "model": body["model"],
            "effort": body.get("output_config", {}).get("effort"),
            "skills": re.findall(r"\\n- ([a-z0-9-]+): ", listed),
            "appended": "You are Raven, the private assistant of Theo (he/him)" in json.dumps(body["system"]),
        }
        return [{"type": "text", "text": json.dumps(knows)}]

    def _form(self, body: Json, texts: list[Json]) -> list[Json]:
        parts = [part for each in texts for part in each["content"] if isinstance(part, dict)]
        if any(each["type"] == "tool_result" for each in parts):
            return [{"type": "text", "text": "ok"}]
        given: Json
        if "You look at stickers" in json.dumps(body["system"]):
            came: dict[int, list[str]] = {}
            for each in parts:
                if each["type"] == "text" and (found := re.match(r"Sticker (\d+), ", each["text"])):
                    came[int(found[1])] = []
                elif each["type"] == "image":
                    came[[*came][-1]].append(each["source"]["media_type"])
            given = {"stickers": [{"number": each, "shows": " ".join(its)} for each, its in came.items()]}
        elif FOR_THE_MEMORY in json.dumps(body["system"]):
            data = json.loads(next(each["text"] for each in parts if each.get("text", "").startswith("{")))
            given = {"text": "\n".join(line for line in data["file"].split("\n") if not WORD.search(line))}
        else:
            data = json.loads(next(each["text"] for each in parts if each.get("text", "").startswith("{")))
            sent, tools = json.dumps(body), [each["name"] for each in body["tools"]]
            had = {"tools": tools, "knows": sorted({*WORD.findall(sent), *MARK.findall(sent)})}
            given = {"memory": f"{data['memory']}\n- HAD {json.dumps(had)}\n", "gone": []}
        return [{"type": "tool_use", "id": f"toolu_{self.requests}", "name": "StructuredOutput", "input": given}]

    def _card(self, body: Json, texts: list[Json]) -> list[Json]:
        data = json.loads(next(each["text"] for each in texts[0]["content"] if each["text"].startswith("{")))
        parts = [part for each in texts for part in each["content"] if isinstance(part, dict)]
        came = [each["content"] for each in parts if each["type"] == "tool_result"]
        tries = re.search(r"TRY (\[.*\])", data["messages"][-1].get("text", ""))
        if len(came) > bool(tries):
            return [{"type": "text", "text": "ok"}]
        if tries and not came:
            tool, given = json.loads(tries[1].replace("~", ""))
        else:
            sent = json.dumps(body)
            said = {
                "tools": [each["name"] for each in body["tools"]],
                "came": json.dumps(came)[:500],
                "knows": sorted({*WORD.findall(sent), *MARK.findall(sent)}),
                "has_a_secret": "MADE-UP-TOKEN" in sent,
            }
            tool, given = "mcp__raven__card", {"shows": "draft", "parts": [{"text": json.dumps(said)}]}
        return [{"type": "tool_use", "id": f"toolu_{self.requests}", "name": tool, "input": given}]


def _short(content: Any) -> Any:
    """A picture or a PDF is only its kind, so that the answer fits in one message."""
    if not isinstance(content, list):
        return content
    return [
        {"type": each["type"], "of": each["source"]["media_type"]} if "source" in each else each for each in content
    ]


if __name__ == "__main__":
    tls = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    tls.minimum_version = ssl.TLSVersion.TLSv1_2
    tls.load_cert_chain("/certs/site.pem", "/certs/site.key")
    serve(AgentApi(), 443, tls, "0.0.0.0")
    while True:
        time.sleep(60)
