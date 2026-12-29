"""No text of anyone may tell the engine of the Agent SDK to do something."""

import json
from typing import Any


def to_json(data: Any) -> str:
    """JSON for a prompt.

    The engine attaches the file for each "@/path" in one, and anyone can write such a path, so no "@" may reach it. It also
    puts tags around parts, so no "<" may reach it, or a message could look like the end of the data. JSON reads the
    escapes as the same characters.
    """
    text = json.dumps(data, ensure_ascii=False)
    return text.replace("@", "\\u0040").replace("<", "\\u003c")
