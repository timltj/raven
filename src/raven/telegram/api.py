"""The Telegram Bot API over HTTPS, and the gateway that every call goes through.

The text of an error never has the token or a message.
"""

import re
from collections.abc import Callable, Iterator, Sequence
from contextlib import contextmanager
from enum import StrEnum
from time import monotonic
from typing import Any, Protocol

import httpx2

from raven.core import events as E
from raven.core.log import Log


class TelegramError(Exception):
    """A call did not succeed."""


class Refusal(StrEnum):
    """What a refusal is about, as far as the app needs to know. Telegram's own text can hold private words, so nothing
    keeps it."""

    NOT_MODIFIED = "not_modified"  # An edit to what the message shows already.
    GONE = "gone"  # The message isn't there any more.
    OTHER = "other"


class TelegramRejectedError(TelegramError):
    """Telegram refused the call, so it had no effect."""

    def __init__(self, code: int, about: Refusal = Refusal.OTHER) -> None:
        super().__init__(f"Telegram refused the call ({code})")
        self.code = code
        self.about = about


class TelegramNotReachedError(TelegramError):
    """The call never left this computer, so it had no effect."""


class TelegramUnknownError(TelegramError):
    """The call may or may not have had an effect."""


class FileTooLargeError(TelegramError):
    """A file has more bytes than the app takes."""


class WritesToPeopleError(Exception):
    """A bug: a part of the app tried to write to someone else than the owner."""


Call = tuple[str, dict[str, Any]]  # A method and all of its parameters.


class Telegram(Protocol):
    def call(self, method: str, **params: Any) -> Any: ...

    def download(self, file: str, most: int, seconds: float) -> bytes:
        """What is in a file: its number at Telegram, how many bytes it may have, and how long this may take."""


# How long one call may take. The loop stands still in most, so what is only a sign gets less: "typing" and the preview
# of an answer, which comes again and again. So does a look for updates, beside the wait that it asks for: to ask again
# loses nothing.
SECONDS = 15
SECONDS_FOR = {"sendChatAction": 3, "sendMessageDraft": 1, "getUpdates": 5}
FILE_PATH = re.compile(r"[\w-][\w.-]*(/[\w-][\w.-]*)*", re.ASCII)


class Gateway:
    """Refuses each call that could write to a person, unless the owner approved it. No part of the app has another way to
    Telegram.

    A call acts in the owner's chats only if it names the connection to their account, and it reaches someone only if it
    names their chat. So both are refused, whatever the method is: a list of forbidden methods would miss the new ones.
    """

    READS_THE_CONNECTION = "getBusinessConnection"
    IN_A_CHAT = ("sendMessage", "sendSticker", "readBusinessMessage")  # All that an approval can be for.

    def __init__(self, telegram: Telegram, owner: Callable[[], int | None], log: Log) -> None:
        """`owner` gives the id of their account, which is also the one of their chat with the bot."""
        self._telegram = telegram
        self._owner = owner
        self._log = log
        self._approved: list[Call] = []

    @contextmanager
    def approval(self, chat: int, calls: Sequence[Call]) -> Iterator[None]:
        """Let exactly these calls through, in this order, each one once, and only in this chat. Only `Send` in
        `cards/send.py` may use this, for one tap of the owner. Whatever is left at the end is void."""
        if any(method not in self.IN_A_CHAT or params.get("chat_id") != chat for method, params in calls):
            self._log.event(E.WRITE_REFUSED)
            raise WritesToPeopleError("this can't be approved")
        self._approved = [(method, dict(params)) for method, params in calls]
        try:
            yield
        finally:
            self._approved = []

    def call(self, method: str, **params: Any) -> Any:
        if not (self._is_for_owner(method, params) or self._is_approved(method, params)):
            self._log.event(E.WRITE_REFUSED)
            raise WritesToPeopleError(f"{method} was refused")
        return self._telegram.call(method, **params)

    def download(self, file: str, most: int, seconds: float) -> bytes:
        """It only reads, so it needs no approval. Beside the loop, only this and the look for updates may be used:
        they change nothing here."""
        return self._telegram.download(file, most, seconds)

    def _is_for_owner(self, method: str, params: dict[str, Any]) -> bool:
        if "business_connection_id" in params:
            return method == self.READS_THE_CONNECTION
        return "chat_id" not in params or (params["chat_id"] is not None and params["chat_id"] == self._owner())

    def _is_approved(self, method: str, params: dict[str, Any]) -> bool:
        """If this is the next call that they approved. It is used up before the call, so whatever Telegram answers, the same
        call never goes out again."""
        if not self._approved or self._approved[0] != (method, params):
            return False
        self._approved.pop(0)
        return True


class TelegramClient:
    """The real Telegram. Only `Gateway` may call it."""

    def __init__(self, token: str, transport: httpx2.BaseTransport | None = None) -> None:
        self._http = httpx2.Client(base_url=f"https://api.telegram.org/bot{token}/", transport=transport)
        self._files = f"https://api.telegram.org/file/bot{token}/"

    def call(self, method: str, **params: Any) -> Any:
        seconds = SECONDS_FOR.get(method, SECONDS)
        wait = params.get("timeout", 0) if method == "getUpdates" else 0
        try:
            response = self._http.post(method, json=params, timeout=wait + seconds)
            body = response.json()
        except (httpx2.ConnectError, httpx2.ConnectTimeout) as error:  # There was no connection to write on.
            raise TelegramNotReachedError(f"No way to Telegram ({type(error).__name__})") from None
        except (httpx2.HTTPError, ValueError) as error:
            # `from None`: the original error text can contain the URL, and so the token.
            raise TelegramUnknownError(f"No clear answer from Telegram ({type(error).__name__})") from None
        if body.get("ok"):
            return body["result"]
        code = int(body.get("error_code", response.status_code))
        if code >= 500:
            raise TelegramUnknownError(f"Telegram had an internal error ({code})")
        raise TelegramRejectedError(code, _about(body.get("description")))

    def download(self, file: str, most: int, seconds: float) -> bytes:
        """The address has the token in it. So it is made here, and only the content of the file leaves this method."""
        until = monotonic() + seconds
        found = self.call("getFile", file_id=file)
        path = found.get("file_path") or ""
        if not FILE_PATH.fullmatch(path):
            raise TelegramRejectedError(404)
        if int(found.get("file_size") or 0) > most:
            raise FileTooLargeError("The file is too large")
        content = bytearray()
        try:
            with self._http.stream("GET", self._files + path, timeout=15) as response:
                code = response.status_code
                if code == 200:
                    for part in response.iter_bytes():
                        content += part
                        if len(content) > most or monotonic() > until:
                            break
        except (httpx2.ConnectError, httpx2.ConnectTimeout) as error:
            raise TelegramNotReachedError(f"No way to Telegram ({type(error).__name__})") from None
        except httpx2.HTTPError as error:
            raise TelegramUnknownError(f"No clear answer from Telegram ({type(error).__name__})") from None
        if code >= 500:
            raise TelegramUnknownError(f"Telegram had an internal error ({code})")
        if code != 200:
            raise TelegramRejectedError(code)
        if len(content) > most:
            raise FileTooLargeError("The file is too large")
        if monotonic() > until:
            raise TelegramUnknownError("The download took too long")
        return bytes(content)


def _about(says: object) -> Refusal:
    """The kind of a refusal, from the start of Telegram's text, such as "Bad Request: message to edit not found"."""
    text = str(says).removeprefix("Bad Request: ")
    if text.startswith("message is not modified"):
        return Refusal.NOT_MODIFIED
    is_gone = text.startswith(("message to edit not found", "message to delete not found", "MESSAGE_ID_INVALID"))
    return Refusal.GONE if is_gone else Refusal.OTHER
