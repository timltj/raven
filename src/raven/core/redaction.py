"""Remove private details from a text before it is stored."""

import re
from collections.abc import Callable, Iterable
from collections.abc import Set as AbstractSet
from hashlib import blake2b

EMAIL = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
PHONE = re.compile(r"\+?\(?\d(?:[\s()./\u2010-\u2015-]{0,3}\d){6,}")
DATE = re.compile(r"(?<!\d)(?:\d{4}[-./]\d{1,2}[-./]\d{1,2}|\d{1,2}[-./]\d{1,2}[-./]\d{4})(?!\d)")
YEAR = re.compile(r"(?:19|20)\d\d")
YEARS = re.compile(rf"{YEAR.pattern}\D+{YEAR.pattern}")
WORD = re.compile(r"[^\W\d_]+")  # Only letters: a file can be called "Mira_Surname_2027.pdf".
REMOVED = re.compile(r"\[\w+ removed\]")


def redact(
    text: str, is_surname: Callable[[str], bool] = lambda word: False, messages: AbstractSet[str] = frozenset()
) -> str:
    """`messages`: the numbers of messages. Telegram counts them up, so one can be as long as a phone number."""

    def is_source(digits: str) -> bool:
        """If there is nothing in it but the messages that a line of a memory comes from, and maybe the year before."""
        parts = re.findall(r"\d+", digits)
        return parts[-1] in messages and all(part in messages or YEAR.fullmatch(part) for part in parts)

    text = EMAIL.sub("[email removed]", text)
    text = PHONE.sub(lambda m: "[number removed]" if _is_phone(m[0]) and not is_source(m[0]) else m[0], text)
    # This also removes a common word that is the same as a surname, such as "long". That is the safe side.
    return WORD.sub(lambda m: "[surname removed]" if is_surname(m[0]) else m[0], text)


def has_letters(text: str) -> bool:
    """If something can be read in a text, beside what is in place of a private detail."""
    return any(letter.isalpha() for letter in REMOVED.sub("", text))


def _is_phone(digits: str) -> bool:
    """False for dates and years, which can have as many digits as a phone number."""
    return not YEARS.fullmatch(digits) and len(re.sub(r"\D", "", DATE.sub("", digits))) >= 7


class Surnames:
    """Knows surnames again without having them on disk: each word of one is kept as a mark that needs the secret."""

    def __init__(self, secret: str) -> None:
        self._key = secret.encode()[:64]

    def marks(self, last_name: str, first_name: str = "") -> list[str]:
        """The marks of a surname, for the disk. A word that is in the first name too must stay in the texts."""
        own = {word.casefold() for word in WORD.findall(first_name)}
        words = {word.casefold() for word in WORD.findall(last_name) if len(word) > 1}
        return sorted(self._mark(word) for word in words - own)

    def among(self, marks: Iterable[str]) -> Callable[[str], bool]:
        known = set(marks)
        return lambda word: bool(known) and self._mark(word.casefold()) in known

    def _mark(self, word: str) -> str:
        return blake2b(word.encode(), key=self._key, digest_size=8).hexdigest()
