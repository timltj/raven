"""Whom the app obeys."""

from tests.raven.fake_telegram import OWNER
from tests.raven.world import MIRA, STRANGER, World


def test_only_the_code_from_the_terminal_pairs_an_account(new: World) -> None:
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


def test_a_second_account_cannot_pair_with_the_same_code(new: World) -> None:
    code = new.printed[-1].split()[-1]
    new.pair()
    new.tell_bot(f"/start {code}", sender=STRANGER)
    new.connect(can_reply=True)
    new.settle()
    assert "When someone writes to you" in new.told[-1]
    assert len(new.events("account_paired")) == 1 and new.events("stranger_ignored")


def test_a_paired_app_prints_no_code_after_a_restart(new: World) -> None:
    new.pair()
    new.printed.clear()
    new.start()
    assert new.printed == []


def test_nothing_is_stored_before_the_owner_pairs(new: World) -> None:
    new.connect()
    new.writes(MIRA, "my hidden")
    new.settle()
    assert "hidden" not in new.stored() and new.claude.requests == []


def test_a_connection_made_before_pairing_still_works(new: World) -> None:
    new.connect()
    new.writes(MIRA, "hidden words")
    new.settle()
    new.pair()
    new.draft("yo")
    assert "yo" in new.cards()[0]


def test_connections_and_chats_of_another_account_are_ignored(new: World) -> None:
    new.pair()
    new.connect(owner=STRANGER, connection="conn-evil")
    new.push("business_message", new.message(MIRA, MIRA, connection="conn-evil", text="my hidden"))
    new.settle()
    new.wait(20)
    assert len(new.told) == 1 and "hidden" not in new.stored() and new.claude.requests == []
    assert new.events("foreign_connection")


def test_messages_and_taps_from_another_account_get_no_answer(world: World) -> None:
    before = len(world.told)
    world.tell_bot("hello", sender=STRANGER)
    world.press(1, "change:1", sender=STRANGER)
    world.settle()
    assert len(world.told) == before and world.telegram.toasts == []
    assert len(world.events("stranger_ignored")) == 2


def test_the_bot_gives_no_answer_in_a_group_also_not_to_the_owner(world: World) -> None:
    before = len(world.told)
    body = {"message_id": 1, "date": int(world.now), "text": "/status", "from": {"id": OWNER}}
    world.push("message", {**body, "chat": {"id": -100, "type": "group"}})
    world.settle()
    assert len(world.told) == before


def test_a_new_id_of_the_connection_counts_at_once(world: World) -> None:
    """Telegram can give a new one when the owner changes the settings of the bot."""
    world.draft("yo")
    world.connect(connection="conn-new", can_reply=True)
    world.push("business_message", world.message(MIRA, MIRA, connection="conn-new", text="hello again"))
    world.settle()
    world.wait(5)
    assert world.asked()[-1] == ("person", "hello again")
    chats = "\n".join(path.read_text() for path in (world.data / "chats").rglob("*.json*"))
    assert "conn-" not in chats


def test_the_owner_sees_that_the_bot_is_disconnected(world: World) -> None:
    world.connect(enabled=False)
    world.settle()
    assert not any(text.startswith("Connected\n") for text in world.told)
    assert any(text.startswith("Disconnected\n") for text in world.told) and world.events("disconnected")
