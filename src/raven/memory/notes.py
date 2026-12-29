"""How a memory looks on its page. Claude ends each line with its source and the numbers of the messages, such as "(the
person wrote it, 24 Dec 2026, 5012, 5015)". The app needs the numbers, and the owner doesn't, so they stay out of sight.

Nothing here changes the memory.
"""

import re

from raven.telegram.rich_text import RichText, italic

IN_BRACKETS = re.compile(r"\(([^()\n]*)\)")
# Only these brackets are a source: with a day, or with who said it.
SOURCE = re.compile(r"\b\d{1,2} [A-Z][a-z]{2} \d{4}\b|^the (?:person|owner)\b")
NUMBERS = re.compile(r"(?:messages? )?\d+(?:\s*[-–]\s*\d+)?")


def as_notes(memory: str) -> RichText:
    whole, end = RichText(), 0
    for found in IN_BRACKETS.finditer(memory):
        if SOURCE.search(found[1]):
            words = [part for part in re.split(r"[,;]\s*", found[1]) if not NUMBERS.fullmatch(part.strip())]
            whole += memory[end : found.start()] + italic(f"({', '.join(words)})")
            end = found.end()
    return whole + memory[end:]
