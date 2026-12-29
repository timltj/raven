"""A whole day with words that anyone would recognise. None of them, and no name or id, may be in the log."""

import re

from raven.core.events import Why, catalogue
from raven.telegram.api import TelegramRejectedError, TelegramUnknownError
from tests.raven.cards import card
from tests.raven.fake_claude import draft
from tests.raven.fake_sdk import Dies, Ends, Uses, asks
from tests.raven.fake_telegram import OWNER, Goes
from tests.raven.harness import CONNECTION, MIRA, MIRA_TWO, OWEN, PRIYA, STRANGER, Harness

LINE = re.compile(r"\S+ \S+  (DEBUG|INFO|WARNING|ERROR|CRITICAL) +\[[A-Z]+-\d{3}\] +[a-z_]+( +[a-z_]+=\S+)*")
SHORT_NAMES = {event.name for event in catalogue()}
# What this day can't have, because the program itself, its first start, MLflow or a bug makes it.
NOT_TODAY = {
    *("app_started", "app_stopped", "app_crashed", "telegram_fails", "telegram_works", "bot_token_refused"),
    *("write_failed", "write_refused", "description_not_set", "voice_copied", "pairing_waits", "work_failed"),
    *("traces_deleted", "mlflow_fails", "mlflow_works", "digest_told", "message_refused"),
    "agent_kept_memory",
}


def writes(harness: Harness, person: int, text: str) -> None:
    harness.writes(person, text)
    harness.settle()
    harness.wait(5)


def talks(harness: Harness) -> None:
    """The conversation: a card, a question, an attachment, a setting, a page of the memory, and an agent that is away."""
    sdk = harness.agent.sdk
    harness.draft("ZEBRA draft", text="ZEBRA question")
    sdk.will([card(harness, MIRA, "ZEBRA two"), "ZEBRA done"])
    harness.replies("ZEBRA wish")
    sdk.will(asks(("ZEBRA which?", ["ZEBRA one", "ZEBRA other"]), then="ZEBRA https://zebra.com/ZEBRA"))
    harness.types("ZEBRA ask")
    harness.tap("ZEBRA other")
    harness.agent_goes_on()
    harness.settle()
    in_chat = harness.sends_file(PRIYA, b"ZEBRA text", "ZEBRA.txt", "ZEBRA caption")["message_id"]
    harness.settle()
    sdk.will([Uses("get_file", lambda: {"chat": PRIYA, "number": in_chat}), "ZEBRA file"])
    harness.types("ZEBRA look")
    harness.gives_file(b"ZEBRA\x00", "ZEBRA.zip", "ZEBRA mine")
    harness.settle()
    for result in (Dies(), Ends({"is_error": True, "api_error_status": 429}), Ends({"stop_reason": "refusal"})):
        sdk.will(result)
        harness.types("ZEBRA three")
    harness.wait(5 * 60)
    harness.types("/settings")
    harness.tap("Sonnet")
    harness.types("/memory")
    harness.tap("How you write")
    harness.agent_stops()
    harness.types("ZEBRA four")
    harness.wait(60)
    harness.agent.start()
    harness.wait(60)
    harness.types("/clear")


def remembers(harness: Harness) -> None:
    """Claude learns from a chat, and then the message is edited and deleted."""
    named = harness.writes(MIRA, "ZEBRA named")
    harness.settle()
    harness.agent.sdk.learns_with = lambda _: {
        "memory": f"- ZEBRA (Mira wrote it, {named['message_id']})\n",
        "gone": [],
    }
    harness.go("2026-12-26 20:00")
    harness.agent.sdk.side_will({"text": "- ZEBRA fixed\n"})
    harness.edits(named, "ZEBRA new")
    harness.settle()
    harness.wait(5)
    harness.deletes(named)
    harness.settle()
    harness.wait(5)


def sends(harness: Harness) -> None:
    """All of a draft, only a part, an unclear one, and refused taps. Then the owner removes the pack."""
    cat = {"file_id": "ZEBRA-id", "file_unique_id": "ZEBRA-file", "type": "regular", "emoji": "🦓"}
    harness.telegram.packs["ZEBRA_pack"] = {"name": "ZEBRA_pack", "title": "ZEBRA", "stickers": [cat]}
    for name in ("ZEBRA_pack", "ZEBRA_gone"):
        harness.push("message", {**harness.message(OWNER, OWNER), "sticker": {**cat, "set_name": name}})
    harness.settle()
    harness.draft("ZEBRA old")
    old = harness.button("Send")
    for goes in ([], [Goes(), Goes(False, TelegramRejectedError(429))], [Goes(True, TelegramUnknownError("ZEBRA"))]):
        harness.claude.will("ZEBRA one", "ZEBRA two", sticker="🦓")
        writes(harness, MIRA, "ZEBRA question")
        harness.telegram.goes = goes
        harness.tap("Send")
    harness.press(*old)
    harness.telegram.fail = {
        "readBusinessMessage": TelegramRejectedError(400),
        "sendSticker": TelegramRejectedError(400),
    }
    harness.claude.will("ZEBRA https://zebra.com/ZEBRA", sticker="🦓")
    writes(harness, MIRA, "ZEBRA link?")
    harness.telegram.goes = []
    harness.tap("Send")
    harness.telegram.fail = {}
    harness.types("/stickers")
    for label in ("ZEBRA", "Remove", "Remove"):
        harness.tap(label)


def fails(harness: Harness) -> None:
    """Every way to fail, and all that nobody stores or can read."""
    body = harness.writes(OWEN, "ZEBRA first")
    harness.settle()
    harness.edits(body, "ZEBRA second")
    harness.push("business_message", body)
    harness.push("business_message", harness.message(OWEN, OWEN, photo=[{}], caption="ZEBRA caption"))
    harness.settle()
    harness.deletes(body)
    harness.deletes(harness.writes(MIRA_TWO, "ZEBRA gone"))  # All that this chat has.
    harness.settle()
    harness.telegram.fail["setMyCommands"] = TelegramRejectedError(400)
    harness.expects_bugs = True
    harness.writes(777000, "ZEBRA code")
    harness.owner_writes(OWNER, "ZEBRA note")
    harness.tell_bot("ZEBRA stranger", sender=STRANGER)
    harness.tell_bot("/ZEBRA help")
    harness.press(1, "ZEBRA:data")
    harness.connect(owner=STRANGER, connection="ZEBRA-conn")
    harness.push("business_message", {"business_connection_id": CONNECTION, "chat": {"id": "ZEBRA"}})
    harness.settle()
    for bad in (*Why, draft("ZEBRA " * 2000), "ZEBRA", Dies(), {"kind": "no_reply"}):
        harness.claude.results = [bad]
        writes(harness, PRIYA, "ZEBRA again")
        harness.wait(5 * 60)
        if bad is Why.MODEL_REFUSED:
            harness.start()
    harness.agent.hold_sides()
    writes(harness, PRIYA, "ZEBRA during")
    harness.writes(PRIYA, "ZEBRA newer")
    harness.settle()
    harness.sides_go_on()
    harness.wait(5)
    harness.owner_writes(PRIYA, "ZEBRA mine")
    harness.settle()
    harness.telegram.fail["sendMessage"] = TelegramRejectedError(400)
    harness.draft("ZEBRA never shown", person=PRIYA, text="ZEBRA")
    del harness.telegram.fail["sendMessage"]
    (harness.data / f"chats/{OWEN}/history.jsonl").write_text("ZEBRA")
    harness.tell_bot("/status")
    harness.connect(enabled=False)
    harness.settle()
    harness.go("2026-12-26 23:00")


def day(harness: Harness) -> None:
    harness.tell_bot("/start ZEBRA")
    harness.pair()
    harness.connect(can_reply=True, can_read_messages=True)
    harness.settle()
    talks(harness)
    sends(harness)
    remembers(harness)
    fails(harness)


def test_a_whole_day_leaves_no_private_word_name_or_number_in_the_log(new: Harness) -> None:
    """And each line has one form, with an event of the catalogue."""
    day(new)
    assert [line for line in new.log if not LINE.fullmatch(line)] == []
    assert {line.split()[4] for line in new.log} <= SHORT_NAMES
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


def test_all_events_of_a_run_share_an_id(harness: Harness) -> None:
    harness.draft("yo")
    names = ["run_started", "run_finished", "card_shown"]
    runs = {line.split("run=")[1].split()[0] for line in harness.events(*names)}
    assert len(harness.events(*names)) == 3 and len(runs) == 1
    harness.draft("two", text="hello?")
    assert len({line.split("run=")[1].split()[0] for line in harness.events("run_started")}) == 2
