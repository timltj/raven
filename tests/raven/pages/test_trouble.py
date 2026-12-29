"""One message when nothing can go on, and it goes when all is well again."""

from raven.core.events import Why
from tests.raven.world import CONNECTION, MIRA, OWEN, World

LIMIT = "Claude's limit is reached"


def troubles(world: World) -> list[str]:
    return [text for text in world.told if "answers wait" in text or ".env" in text]


def writes(world: World, person: int, text: str = "hi") -> None:
    world.writes(person, text)
    world.settle()
    world.wait(5)


def test_the_limit_gives_one_message_for_all_chats_and_the_work_goes_on_by_itself(world: World) -> None:
    world.claude.will_fail(Why.PLAN_LIMIT, times=8)
    writes(world, MIRA)
    writes(world, OWEN)
    for _ in range(3):
        world.wait(5 * 60)
    assert len(troubles(world)) == 1 and troubles(world)[0].startswith(LIMIT)
    assert len([text for text in world.telegram.sounds if LIMIT in text]) == 1
    assert len(world.events("trouble_told")) == 1
    world.wait(5 * 60)
    assert troubles(world) == [] and world.cards("Mira") and world.cards("Owen") and world.events("trouble_over")


def test_a_restart_doesnt_say_it_again_and_still_takes_it_away(world: World) -> None:
    world.claude.will_fail(Why.SERVICE_DOWN, times=2)
    writes(world, MIRA)
    world.start()
    world.wait(5 * 60)
    assert len(troubles(world)) == 1 and len(world.events("trouble_told")) == 1
    world.start()
    world.wait(5 * 60)
    assert troubles(world) == [] and world.cards()


def test_a_run_that_fails_for_itself_is_no_trouble(world: World) -> None:
    world.claude.will_fail(Why.DECLINED)
    writes(world, MIRA)
    assert troubles(world) == []


def test_it_comes_back_each_day_while_it_lasts_because_telegram_can_have_deleted_it(world: World) -> None:
    world.claude.will_fail(Why.PLAN_LIMIT, times=1000)
    writes(world, MIRA)
    for message in list(world.telegram.bot_chat):
        world.telegram.owner_deletes(message)
    world.wait(23 * 3600)
    assert troubles(world) == []
    world.wait(3600)
    assert len(troubles(world)) == 1
    world.wait(24 * 3600)
    assert len(troubles(world)) == 1 and len(world.events("trouble_told")) == 3  # The new one took its place.
    world.claude.results.clear()
    world.wait(5 * 60)
    assert troubles(world) == [] and world.events("trouble_over")


def disconnected(world: World) -> list[str]:
    return [text for text in world.told if text.startswith("Disconnected\n")]


def test_the_message_that_the_bot_is_disconnected_comes_back_each_day_too(world: World) -> None:
    world.connect(enabled=False)
    world.settle()
    for message in list(world.telegram.bot_chat):
        world.telegram.owner_deletes(message)
    world.wait(23 * 3600)
    assert disconnected(world) == []
    world.telegram.sounds.clear()
    world.wait(3600)
    assert len(disconnected(world)) == 1 and world.telegram.sounds == disconnected(world)
    world.start()
    world.wait(24 * 3600)
    assert len(disconnected(world)) == 1  # The new one took its place.
    world.connect(can_reply=True)
    world.settle()
    world.wait(24 * 3600)
    assert disconnected(world) == [] and any(text.startswith("Connected\n") for text in world.told)


def test_a_disconnection_that_only_the_status_saw_is_told_and_goes_too(world: World) -> None:
    world.telegram.connections[CONNECTION]["is_enabled"] = False  # The update about it never came.
    world.types("/status")
    assert len(disconnected(world)) == 1
    world.telegram.connections[CONNECTION]["is_enabled"] = True
    world.types("/status")
    assert disconnected(world) == []
