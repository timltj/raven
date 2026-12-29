"""The download of a file. Its address has the token of the bot in it, so nobody but the client may ever see it."""

import logging
import traceback
from collections.abc import Callable, Iterator

import httpx2
import pytest

from raven.cli import quiet_libraries
from raven.core.log import Log
from raven.telegram.api import (
    FileTooLarge,
    Gateway,
    TelegramClient,
    TelegramError,
    TelegramNotReached,
    TelegramRejected,
    TelegramUnknown,
)
from tests.raven.fake_telegram import OWNER

TOKEN = "123:SECRET-TOKEN"
Answer = Callable[[httpx2.Request], httpx2.Response]


def client(file: Answer, **found: object) -> tuple[TelegramClient, list[str]]:
    """`found` is what `getFile` gives, and `file` answers the download."""
    asked = []

    def answer(request: httpx2.Request) -> httpx2.Response:
        asked.append(str(request.url))
        if request.url.path.endswith("/getFile"):
            return httpx2.Response(200, json={"ok": True, "result": {"file_path": "photos/file_1.jpg", **found}})
        return file(request)

    return TelegramClient(TOKEN, httpx2.MockTransport(answer)), asked


def gives(content: bytes) -> Answer:
    return lambda _: httpx2.Response(200, content=content)


def fails(error: type[httpx2.TransportError]) -> Answer:
    def answer(request: httpx2.Request) -> httpx2.Response:
        raise error(f"no answer from {request.url}", request=request)

    return answer


def test_a_file_comes_through_the_gateway() -> None:
    telegram, asked = client(gives(b"PICTURE"))
    gateway = Gateway(telegram, lambda: OWNER, Log(lambda line: None, lambda: 0.0, "key"))
    assert gateway.download("the-file", most=100, seconds=5) == b"PICTURE"
    assert asked == [
        "https://api.telegram.org/bot123:SECRET-TOKEN/getFile",
        "https://api.telegram.org/file/bot123:SECRET-TOKEN/photos/file_1.jpg",
    ]


def test_a_file_that_telegram_calls_too_large_is_not_downloaded() -> None:
    telegram, asked = client(gives(b"x"), file_size=101)
    with pytest.raises(FileTooLarge):
        telegram.download("the-file", most=100, seconds=5)
    assert len(asked) == 1


def test_the_download_stops_at_the_limit_whatever_telegram_said() -> None:
    came = []

    def endless() -> Iterator[bytes]:
        while True:
            came.append(1)
            yield b"x" * 50

    telegram, _ = client(lambda _: httpx2.Response(200, content=endless()), file_size=10)
    with pytest.raises(FileTooLarge):
        telegram.download("the-file", most=100, seconds=5)
    assert len(came) < 10


def test_a_download_has_an_end() -> None:
    telegram, _ = client(gives(b"x"))
    with pytest.raises(TelegramUnknown):
        telegram.download("the-file", most=100, seconds=0)


@pytest.mark.parametrize(
    "path", [None, "", "../../getMe", "photos/../x", "//evil.test/x", "https://evil.test/x", "a?b"]
)
def test_a_path_that_is_none_is_not_asked_for(path: str | None) -> None:
    telegram, asked = client(gives(b"x"), file_path=path)
    with pytest.raises(TelegramRejected):
        telegram.download("the-file", most=100, seconds=5)
    assert len(asked) == 1


@pytest.mark.parametrize(
    ("file", "means"),
    [
        (lambda request: httpx2.Response(404, text=str(request.url)), TelegramRejected),
        (lambda request: httpx2.Response(302, headers={"location": f"{request.url}/x"}), TelegramRejected),
        (lambda request: httpx2.Response(502, text=str(request.url)), TelegramUnknown),
        (fails(httpx2.ConnectError), TelegramNotReached),
        (fails(httpx2.ReadTimeout), TelegramUnknown),
        (gives(b"x" * 101), FileTooLarge),
        (gives(b"fine"), None),
    ],
)
def test_the_address_is_in_no_log_and_no_error(
    caplog: pytest.LogCaptureFixture, file: Answer, means: type[TelegramError] | None
) -> None:
    caplog.set_level(logging.DEBUG)
    quiet_libraries()
    telegram, asked = client(file)
    text = ""
    try:
        telegram.download("the-file", most=100, seconds=5)
        assert means is None
    except TelegramError as error:
        assert type(error) is means
        text = "".join(traceback.format_exception(error)) + repr(error)
    assert len(asked) == 2 and "SECRET-TOKEN" in asked[1]
    assert "SECRET-TOKEN" not in text + caplog.text and "file_1" not in text + caplog.text


@pytest.mark.parametrize(
    ("method", "seconds"),
    [("sendChatAction", 3), ("sendMessageDraft", 1), ("sendMessage", 15)],
)
def test_a_sign_that_nobody_waits_for_holds_the_loop_only_for_a_moment(method: str, seconds: int) -> None:
    limits = []

    def answer(request: httpx2.Request) -> httpx2.Response:
        limits.append(request.extensions["timeout"]["read"])
        return httpx2.Response(200, json={"ok": True, "result": True})

    TelegramClient(TOKEN, httpx2.MockTransport(answer)).call(method, chat_id=OWNER)
    assert limits == [seconds]
