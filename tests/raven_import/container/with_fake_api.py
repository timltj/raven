"""The import in its container, with a fake Claude API beside it. The real Agent SDK asks it, and Claude says only what this
API says. Everything is made up."""

import os
import re
import sys

sys.path.insert(0, "/trial")

from fake_api import Api, Json, serve  # type: ignore[import-not-found]

from raven_import.cli import main


class Memories(Api):  # type: ignore[misc]
    """One line for each chat, with the private words that it got. It has no answer for a login that isn't the one of
    `.env`, or for a side session with a tool."""

    def answer(self, body: Json) -> list[Json]:
        self.requests += 1
        tools = {tool["name"] for tool in body.get("tools") or []} - {"DeferredToolPlaceholder"}
        is_right = tools == {"StructuredOutput"} and self.paid_with.get("authorization") == "Bearer MADE-UP"
        texts = str(body["messages"])
        if not is_right or "tool_result" in texts:
            return [{"type": "text", "text": "ok"}]
        given = {"memory": f"- Wrote {' '.join(re.findall(r'PRIVATE-[A-Z]', texts))}\n", "gone": []}
        return [{"type": "tool_use", "id": f"toolu_{self.requests:04}", "name": "StructuredOutput", "input": given}]


os.environ["ANTHROPIC_BASE_URL"] = "http://127.0.0.1:443"
serve(Memories())
main()
