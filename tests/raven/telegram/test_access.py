"""Whom the app obeys."""

from tests.raven.fake_telegram import OWNER
from tests.raven.harness import MIRA, STRANGER, Harness


def test_only_the_code_from_the_terminal_pairs_an_account(new: Harness) -> None:
    code = new.printed[-1].split()[-1]
    new.tell_bot("/start", sender=STRANGER)
    new.tell_bot("/start 12345678", sender=STRANGER)
    new.settle()
    assert new.told == [] and len(new.events("wrong_code")) == 2
    new.tell_bot(code)
    new.settle()
    assert "I'm Raven" in new.told[-1]
    assert new.events("account_paired")[0].split()[2:] == ["INFO", "[AUTH-001]", "account_paired"]
    assert code not in "\n".join(new.log)


def test_a_second_account_cannot_pair_with_the_same_code(new: Harness) -> None:
    code = new.printed[-1].split()[-1]
    new.pair()
    new.tell_bot(f"/start {code}", sender=STRANGER)
    new.connect(can_reply=True)
    new.settle()
    assert "When someone writes to you" in new.told[-1]
    assert len(new.events("account_paired")) == 1 and new.events("stranger_ignored")


def test_a_paired_app_prints_no_code_after_a_restart(new: Harness) -> None:
    new.pair()
    new.printed.clear()
    new.start()
    assert new.printed == []


def test_nothing_is_stored_before_the_owner_pairs(new: Harness) -> None:
    new.connect()
    new.writes(MIRA, "my hidden")
    new.settle()
    assert "hidden" not in new.stored() and new.claude.requests == []


def test_a_connection_made_before_pairing_still_works(new: Harness) -> None:
    new.connect()
    new.writes(MIRA, "hidden words")
    new.settle()
    new.pair()
    new.draft("yo")
    assert "yo" in new.cards()[0]


def test_connections_and_chats_of_another_account_are_ignored(new: Harness) -> None:
    new.pair()
    new.connect(owner=STRANGER, connection="conn-evil")
    new.push("business_message", new.message(MIRA, MIRA, connection="conn-evil", text="my hidden"))
    new.settle()
    new.wait(20)
    assert len(new.told) == 1 and "hidden" not in new.stored() and new.claude.requests == []
    assert new.events("foreign_connection")


def test_messages_and_taps_from_another_account_get_no_answer(harness: Harness) -> None:
    before = len(harness.told)
    harness.tell_bot("hello", sender=STRANGER)
    harness.press(1, "change:1", sender=STRANGER)
    harness.settle()
    assert len(harness.told) == before and harness.telegram.toasts == []
    assert len(harness.events("stranger_ignored")) == 2


def test_the_bot_gives_no_answer_in_a_group_also_not_to_the_owner(harness: Harness) -> None:
    before = len(harness.told)
    body = {"message_id": 1, "date": int(harness.now), "text": "/status", "from": {"id": OWNER}}
    harness.push("message", {**body, "chat": {"id": -100, "type": "group"}})
    harness.settle()
    assert len(harness.told) == before


def test_a_new_id_of_the_connection_counts_at_once(harness: Harness) -> None:
    """Telegram can give a new one when the owner changes the settings of the bot."""
    harness.draft("yo")
    harness.connect(connection="conn-new", can_reply=True)
    harness.push("business_message", harness.message(MIRA, MIRA, connection="conn-new", text="hello again"))
    harness.settle()
    harness.wait(5)
    assert harness.asked()[-1] == ("person", "hello again")
    chats = "\n".join(path.read_text() for path in (harness.data / "chats").rglob("*.json*"))
    assert "conn-" not in chats
