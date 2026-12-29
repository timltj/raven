"""The address of a download has the token of the bot in it. The whole app runs here, with the real client of Telegram
for the downloads, and each way in which one can end."""

import logging
from collections.abc import Callable

import httpx2
import pytest

from raven.cli import quiet_libraries
from raven.telegram.api import TelegramClient
from tests.raven.harness import Harness
from tests.raven.sample_files import PNG

TOKEN = "123:SECRET-TOKEN"


def cuts_off(request: httpx2.Request) -> httpx2.Response:
    raise httpx2.ReadError(f"cut off: {request.url}", request=request)


@pytest.mark.parametrize(
    "file",
    [
        lambda request: httpx2.Response(200, content=PNG),
        lambda request: httpx2.Response(404, text=str(request.url)),
        cuts_off,
    ],
)
def test_it_is_in_no_log_no_file_nothing_that_claude_gets_and_nothing_that_the_owner_sees(
    harness: Harness, caplog: pytest.LogCaptureFixture, file: Callable[[httpx2.Request], httpx2.Response]
) -> None:
    caplog.set_level(logging.DEBUG)
    quiet_libraries()
    asked = []

    def answer(request: httpx2.Request) -> httpx2.Response:
        asked.append(str(request.url))
        if request.url.path.endswith("/getFile"):
            return httpx2.Response(200, json={"ok": True, "result": {"file_path": "photos/SECRET-PATH.jpg"}})
        return file(request)

    client = TelegramClient(TOKEN, httpx2.MockTransport(answer))
    harness.telegram.download = client.download  # type: ignore[method-assign]
    harness.gives_file(PNG, caption="look")
    assert len(asked) == 2 and "SECRET-TOKEN" in asked[1]
    agent = [each.read_bytes().decode("utf-8", "ignore") for each in harness.agent.folder.rglob("*") if each.is_file()]
    claude = "\n".join([*harness.agent.sdk.prompts, *agent])
    seen = "\n".join([caplog.text, *harness.log, *harness.printed, *harness.told, harness.stored(), claude])
    assert "look" in claude and "SECRET-TOKEN" not in seen and "SECRET-PATH" not in seen
    assert harness.events("file_opened", "file_not_opened")
