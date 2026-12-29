"""The address of a download has the token of the bot in it. The whole app runs here, with the real client of Telegram
for the downloads, and each way in which one can end."""

import logging
from collections.abc import Callable

import httpx2
import pytest

from raven.cli import quiet_libraries
from raven.telegram.api import TelegramClient
from tests.raven.made_up_files import PNG
from tests.raven.world import World

TOKEN = "123:SECRET-TOKEN"


def cuts_off(request: httpx2.Request) -> httpx2.Response:
    raise httpx2.ReadError(f"cut off: {request.url}", request=request)


@pytest.mark.parametrize(
    "file",
    [
        lambda request: httpx2.Response(200, content=PNG),
        lambda request: httpx2.Response(200, content=str(request.url).encode()[:5] + b"\x00"),
        lambda request: httpx2.Response(404, text=str(request.url)),
        lambda request: httpx2.Response(500, text=str(request.url)),
        lambda request: httpx2.Response(302, headers={"location": str(request.url)}),
        cuts_off,
    ],
)
def test_it_is_in_no_log_no_file_nothing_that_claude_gets_and_nothing_that_the_owner_sees(
    world: World, caplog: pytest.LogCaptureFixture, file: Callable[[httpx2.Request], httpx2.Response]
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
    world.telegram.download = client.download  # type: ignore[method-assign]
    world.gives_file(PNG, caption="look")
    assert len(asked) == 2 and "SECRET-TOKEN" in asked[1]
    agent = [each.read_bytes().decode("utf-8", "ignore") for each in world.agent.folder.rglob("*") if each.is_file()]
    claude = "\n".join([*world.agent.sdk.prompts, *agent])
    seen = "\n".join([caplog.text, *world.log, *world.printed, *world.told, world.stored(), claude])
    assert "look" in claude and "SECRET-TOKEN" not in seen and "SECRET-PATH" not in seen
    assert world.events("file_opened", "file_not_opened")
