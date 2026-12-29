"""A whole day with words that anyone would recognise. None of them, and no name or id, may be in the log."""

import re

from raven.core.events import Why, catalogue
from raven.telegram.api import TelegramRejected, TelegramUnknown
from tests.raven.cards import card
from tests.raven.fake_claude import draft
from tests.raven.fake_sdk import Dies, Ends, Uses, asks
from tests.raven.fake_telegram import OWNER, Goes
from tests.raven.world import CONNECTION, MIRA, MIRA_TWO, OWEN, PRIYA, STRANGER, World

LINE = re.compile(r"\S+ \S+  (DEBUG|INFO|WARNING|ERROR|CRITICAL) +\[[A-Z]+-\d{3}\] +[a-z_]+( +[a-z_]+=\S+)*")
SHORT_NAMES = {event.name for event in catalogue()}
# What this day can't have, because the program itself, its first start, MLflow or a bug makes it.
NOT_TODAY = {
    *("app_started", "app_stopped", "app_crashed", "telegram_fails", "telegram_works", "bot_token_refused"),
    *("write_failed", "write_refused", "description_not_set", "voice_copied", "pairing_waits", "work_failed"),
    *("traces_deleted", "mlflow_fails", "mlflow_works", "digest_told", "message_refused"),
    "agent_kept_memory",
}


def writes(world: World, person: int, text: str) -> None:
    world.writes(person, text)
    world.settle()
    world.wait(5)


def talks(world: World) -> None:
    """The conversation: a card, a question, an attachment, a setting, a page of the memory, and an agent that is away."""
    sdk = world.agent.sdk
    world.draft("ZEBRA draft", text="ZEBRA question")
    sdk.will([card(world, MIRA, "ZEBRA two"), "ZEBRA done"])
    world.replies("ZEBRA wish")
    sdk.will(asks(("ZEBRA which?", ["ZEBRA one", "ZEBRA other"]), then="ZEBRA https://zebra.com/ZEBRA"))
    world.types("ZEBRA ask")
    world.tap("ZEBRA other")
    world.agent_goes_on()
    world.settle()
    in_chat = world.sends_file(PRIYA, b"ZEBRA text", "ZEBRA.txt", "ZEBRA caption")["message_id"]
    world.settle()
    sdk.will([Uses("get_file", lambda: {"chat": PRIYA, "number": in_chat}), "ZEBRA file"])
    world.types("ZEBRA look")
    world.gives_file(b"ZEBRA\x00", "ZEBRA.zip", "ZEBRA mine")
    world.settle()
    for result in (Dies(), Ends({"is_error": True, "api_error_status": 429}), Ends({"stop_reason": "refusal"})):
        sdk.will(result)
        world.types("ZEBRA three")
    world.wait(5 * 60)
    world.types("/settings")
    world.tap("Sonnet")
    world.types("/memory")
    world.tap("How you write")
    world.agent_stops()
    world.types("ZEBRA four")
    world.wait(60)
    world.agent.start()
    world.wait(60)
    world.types("/clear")


def remembers(world: World) -> None:
    """Claude learns from a chat, and then the message is edited and deleted."""
    named = world.writes(MIRA, "ZEBRA named")
    world.settle()
    world.agent.sdk.learns_with = lambda _: {"memory": f"- ZEBRA (Mira wrote it, {named['message_id']})\n", "gone": []}
    world.go("2026-12-26 20:00")
    world.agent.sdk.side_will({"text": "- ZEBRA fixed\n"})
    world.edits(named, "ZEBRA new")
    world.settle()
    world.wait(5)
    world.deletes(named)
    world.settle()
    world.wait(5)


def sends(world: World) -> None:
    """All of a draft, only a part, an unclear one, and refused taps. Then the owner removes the pack."""
    cat = {"file_id": "ZEBRA-id", "file_unique_id": "ZEBRA-file", "type": "regular", "emoji": "🦓"}
    world.telegram.packs["ZEBRA_pack"] = {"name": "ZEBRA_pack", "title": "ZEBRA", "stickers": [cat]}
    for name in ("ZEBRA_pack", "ZEBRA_gone"):
        world.push("message", {**world.message(OWNER, OWNER), "sticker": {**cat, "set_name": name}})
    world.settle()
    world.draft("ZEBRA old")
    old = world.button("Send")
    for goes in ([], [Goes(), Goes(False, TelegramRejected(429))], [Goes(True, TelegramUnknown("ZEBRA"))]):
        world.claude.will("ZEBRA one", "ZEBRA two", sticker="🦓")
        writes(world, MIRA, "ZEBRA question")
        world.telegram.goes = goes
        world.tap("Send")
    world.press(*old)
    world.telegram.fail = {"readBusinessMessage": TelegramRejected(400), "sendSticker": TelegramRejected(400)}
    world.claude.will("ZEBRA https://zebra.com/ZEBRA", sticker="🦓")
    writes(world, MIRA, "ZEBRA link?")
    world.telegram.goes = []
    world.tap("Send")
    world.telegram.fail = {}
    world.types("/stickers")
    for label in ("ZEBRA", "Remove", "Remove"):
        world.tap(label)


def fails(world: World) -> None:
    """Every way to fail, and all that nobody stores or can read."""
    body = world.writes(OWEN, "ZEBRA first")
    world.settle()
    world.edits(body, "ZEBRA second")
    world.push("business_message", body)
    world.push("business_message", world.message(OWEN, OWEN, photo=[{}], caption="ZEBRA caption"))
    world.settle()
    world.deletes(body)
    world.deletes(world.writes(MIRA_TWO, "ZEBRA gone"))  # All that this chat has.
    world.settle()
    world.telegram.fail["setMyCommands"] = TelegramRejected(400)
    world.expects_bugs = True
    world.writes(777000, "ZEBRA code")
    world.owner_writes(OWNER, "ZEBRA note")
    world.tell_bot("ZEBRA stranger", sender=STRANGER)
    world.tell_bot("/ZEBRA help")
    world.press(1, "ZEBRA:data")
    world.connect(owner=STRANGER, connection="ZEBRA-conn")
    world.push("business_message", {"business_connection_id": CONNECTION, "chat": {"id": "ZEBRA"}})
    world.settle()
    for bad in (*Why, draft("ZEBRA" * 2000), "ZEBRA", Dies(), {"kind": "no_reply"}):
        world.claude.results = [bad]
        writes(world, PRIYA, "ZEBRA again")
        world.wait(5 * 60)
        if bad is Why.MODEL_REFUSED:
            world.start()
    world.agent.hold_sides()
    writes(world, PRIYA, "ZEBRA during")
    world.writes(PRIYA, "ZEBRA newer")
    world.settle()
    world.sides_go_on()
    world.wait(5)
    world.owner_writes(PRIYA, "ZEBRA mine")
    world.settle()
    world.telegram.fail["sendMessage"] = TelegramRejected(400)
    world.draft("ZEBRA never shown", person=PRIYA, text="ZEBRA")
    del world.telegram.fail["sendMessage"]
    (world.data / f"chats/{OWEN}/history.jsonl").write_text("ZEBRA")
    world.tell_bot("/status")
    world.connect(enabled=False)
    world.settle()
    world.go("2026-12-26 23:00")


def day(world: World) -> None:
    world.tell_bot("/start ZEBRA")
    world.pair()
    world.connect(can_reply=True, can_read_messages=True)
    world.settle()
    talks(world)
    sends(world)
    remembers(world)
    fails(world)


def test_a_whole_day_leaves_no_private_word_name_or_number_in_the_log(new: World) -> None:
    day(new)
    log = "\n".join(new.log)
    assert "ZEBRA" in new.stored() and len(new.log) > 100  # The day really happened.
    private = [
        "ZEBRA",
        "Mira",
        "Owen",
        "Priya",
        "Theo",
        "surname",
        "Fakename",
        "Madeup",
        CONNECTION,
        "VOICE",
        "ME-FACT",
    ]
    numbers = [str(each) for each in (OWNER, MIRA, MIRA_TWO, OWEN, PRIYA, STRANGER, 777000)]
    fields = " ".join(re.findall(r"[a-z_]+=\S+", log))
    assert [word for word in private if word in log] == []
    assert [number for number in numbers if re.search(rf"=\D*{number}\b", fields)] == []
    assert SHORT_NAMES - {line.split()[4] for line in new.log} - NOT_TODAY == set()  # Every other event was in it.


def test_every_line_has_one_form_and_names_an_event_of_the_catalogue(new: World) -> None:
    day(new)
    assert [line for line in new.log if not LINE.fullmatch(line)] == []
    assert {line.split()[4] for line in new.log} <= SHORT_NAMES


def test_all_events_of_a_run_share_an_id(world: World) -> None:
    world.draft("yo")
    names = ["run_started", "run_finished", "card_shown"]
    runs = {line.split("run=")[1].split()[0] for line in world.events(*names)}
    assert len(world.events(*names)) == 3 and len(runs) == 1
    world.draft("two", text="hello?")
    assert len({line.split("run=")[1].split()[0] for line in world.events("run_started")}) == 2
