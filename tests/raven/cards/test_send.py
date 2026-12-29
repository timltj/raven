"""What goes out after a tap on Send: exactly what the card shows, once, and in that chat only.

The fixture checks one more thing in every test: a person gets nothing that no tapped card showed.
"""

import json

import pytest

from raven.telegram.api import FileTooLargeError, TelegramNotReachedError, TelegramRejectedError, TelegramUnknownError
from tests.raven.fake_telegram import OWNER, Goes
from tests.raven.harness import MIRA, OWEN, STRANGER, Harness
from tests.raven.sample_files import MP4, PDF
from tests.raven.stickers.test_stickers import sticker

OLD = "This card is old, so I sent nothing."
HOUR = 3600


def test_a_tap_sends_each_bubble_as_a_message_and_the_card_goes(harness: Harness) -> None:
    harness.draft("pretty good haha 😂", "u?")
    assert harness.got() == []
    harness.tap("Send")
    assert harness.got() == ["pretty good haha 😂", "u?"]
    assert harness.cards() == [] and harness.telegram.toasts == ["Sent."]
    assert list(harness.telegram.people) == [MIRA]


# --- a tap that sends nothing ---


def test_a_second_tap_sends_nothing(harness: Harness) -> None:
    harness.draft("yo")
    send = harness.button("Send")
    harness.press(*send)
    harness.press(*send)
    harness.settle()
    harness.press(*send)
    harness.settle()
    assert harness.got() == ["yo"]
    assert harness.telegram.toasts == ["Sent.", OLD, OLD]
    assert "why=old_card" in harness.events("send_refused")[0]


def test_an_old_card_sends_nothing(harness: Harness) -> None:
    harness.draft("one")
    old = harness.button("Send")
    harness.draft("two", text="hello?")
    harness.press(*old)
    harness.settle()
    assert harness.got() == [] and harness.telegram.toasts == [OLD] and harness.cards() == ["Draft for Mira\n\ntwo"]


@pytest.mark.parametrize("change", ["new", "edit", "owner"])
def test_a_tap_after_the_chat_changed_sends_nothing(harness: Harness, change: str) -> None:
    first = harness.writes(MIRA, "seven?")
    harness.draft("sure", text="ok?")
    send = harness.button("Send")
    if change == "new":
        harness.writes(MIRA, "wait, no")
    elif change == "edit":
        harness.edits(first, "eight?")
    else:
        harness.owner_writes(MIRA, "cannot")
    harness.press(*send)  # In the same batch, and the card is still there.
    harness.settle()
    assert harness.got() == []
    assert harness.telegram.toasts[0] == OLD if change == "owner" else "chat has changed" in harness.telegram.toasts[0]


def test_a_tap_never_reaches_another_chat(harness: Harness) -> None:
    """The data of a button names a chat. It counts only if this message is the card of that chat."""
    harness.draft("for mira")
    card, _ = harness.button("Send")
    harness.draft("for owen", person=OWEN)
    harness.press(card, f"send:{OWEN}")
    harness.settle()
    assert harness.telegram.people == {} and harness.telegram.toasts == [OLD]
    harness.press(card, f"send:{MIRA}")
    harness.settle()
    assert harness.got() == ["for mira"] and harness.got(OWEN) == []


def test_only_the_owners_tap_sends(harness: Harness) -> None:
    harness.draft("yo")
    harness.press(*harness.button("Send"), sender=STRANGER)
    harness.settle()
    assert harness.got() == [] and harness.telegram.toasts == []


def test_only_a_draft_can_be_sent(harness: Harness) -> None:
    harness.claude.will_ask("Free on Sat?")
    harness.writes(MIRA, "hey")
    harness.settle()
    harness.wait(5)
    assert "Send" not in harness.labels()
    harness.press(max(harness.telegram.bot_chat), f"send:{MIRA}")
    harness.settle()
    assert harness.got() == [] and harness.telegram.toasts == [OLD]


# --- a card without Send ---


def test_send_goes_and_comes_with_the_right(harness: Harness) -> None:
    harness.draft("yo")
    send = harness.button("Send")
    harness.connect()
    harness.press(*send)
    harness.settle()
    assert harness.got() == [] and "right to reply is off" in harness.telegram.toasts[0]
    assert "Send" not in harness.labels() and "right to reply is off" in harness.cards()[0]
    harness.connect(connection="conn-new", can_reply=True)
    harness.settle()
    assert harness.cards() == ["Draft for Mira\n\nyo"]
    harness.tap("Send")
    assert harness.got() == ["yo"]
    assert harness.telegram.people[MIRA][0]["business_connection_id"] == "conn-new"


def test_a_disconnected_bot_offers_no_send(harness: Harness) -> None:
    harness.draft("yo")
    harness.connect(enabled=False, can_reply=True)
    harness.settle()
    assert "Send" not in harness.labels() and "disconnected" in harness.cards()[0]


def test_send_goes_a_day_after_the_last_message_of_the_person(harness: Harness) -> None:
    harness.draft("yo")
    send = harness.button("Send")
    harness.wait(23 * HOUR)
    assert "Send" in harness.labels()
    harness.wait(HOUR)
    assert "Send" not in harness.labels() and "24 hours" in harness.cards()[0]
    harness.press(*send)
    harness.settle()
    assert harness.got() == [] and "24 hours" in harness.telegram.toasts[0]
    assert "why=too_late" in harness.events("send_refused")[0]


# --- mark as read ---


def test_the_chat_is_marked_as_read_after_a_send_and_at_no_other_time(harness: Harness) -> None:
    harness.writes(MIRA, "yo")
    harness.draft("hey", text="u there?")
    newest = harness.telegram.newest[MIRA]
    harness.replies("shorter")
    assert harness.telegram.read == []
    harness.tap("Send")
    harness.wait(60)
    assert harness.telegram.read == [(MIRA, newest)] and harness.events("chat_read")


def test_without_the_right_to_read_a_send_still_works(harness: Harness) -> None:
    harness.connect(can_reply=True)
    harness.draft("hey")
    harness.tap("Send")
    assert harness.got() == ["hey"] and harness.telegram.toasts == ["Sent."]
    assert "readBusinessMessage" not in [method for method, _ in harness.telegram.calls]


def test_a_chat_that_cannot_be_marked_as_read_changes_nothing_else(harness: Harness) -> None:
    harness.draft("hey")
    harness.telegram.fail["readBusinessMessage"] = TelegramUnknownError("x")
    harness.tap("Send")
    assert harness.got() == ["hey"] and harness.cards() == [] and harness.telegram.toasts == ["Sent."]
    assert harness.events("read_failed")


# --- parts that reply to a message ---


def replies_to(harness: Harness) -> list[int | None]:
    """Which message each one that she got replies to."""
    return [each.get("reply_to_message", {}).get("message_id") for each in harness.telegram.people[MIRA]]


def quiet(harness: Harness) -> None:
    harness.settle()
    harness.wait(5)


def test_each_part_replies_to_its_own_message_as_the_card_shows_it(harness: Harness) -> None:
    film = harness.writes(MIRA, "did you like the film?")["message_id"]
    time = harness.writes(MIRA, "also what time tmr")["message_id"]
    harness.claude.will("sorry, long day", ("loved it", film), ("7?", time), "u?")
    quiet(harness)
    [card] = harness.cards()
    assert card.startswith('Draft for Mira\n\nsorry, long day\n\n↩ to "did you like the film?"\nloved it\n\n')
    assert card.endswith('\n\nloved it\n\n↩ to "also what time tmr"\n7?\n\nu?'[2:])
    harness.tap("Send")
    assert harness.got() == ["sorry, long day", "loved it", "7?", "u?"]
    assert replies_to(harness) == [None, film, time, None] and harness.telegram.toasts == ["Sent."]


def test_a_sticker_can_reply_to_a_message_too(harness: Harness) -> None:
    harness.push("business_message", harness.message(MIRA, OWNER, sticker=sticker("cat", "😂")))
    fell = harness.writes(MIRA, "i fell over")["message_id"]
    harness.claude.will("nooo", sticker="😂", sticker_reply_to=fell)
    quiet(harness)
    assert harness.cards()[0].endswith('nooo\n\n↩ to "i fell over"\nThen the sticker above.')
    harness.tap("Send")
    assert len(harness.got()) == 2 and replies_to(harness) == [None, fell]


def test_a_number_that_is_no_message_of_the_chat_gives_a_normal_message(harness: Harness) -> None:
    other = harness.owner_writes(OWEN, "hi")["message_id"]
    own = harness.writes(MIRA, "hi")["message_id"]
    harness.claude.will(("yo", other), ("sup", own), ("u?", -1))
    quiet(harness)
    assert harness.cards() == ['Draft for Mira\n\nyo\n\n↩ to "hi"\nsup\n\nu?']
    harness.tap("Send")
    assert replies_to(harness) == [None, own, None]


def test_the_owner_hears_if_telegram_left_out_a_reply(harness: Harness) -> None:
    """It does so by itself if the answered message is gone, and no setting stops it."""
    number = harness.writes(MIRA, "did you like it?")["message_id"]
    harness.claude.will(("loved it", number))
    quiet(harness)
    harness.telegram.goes = [Goes(as_reply=False)]
    harness.tap("Send")
    assert harness.got() == ["loved it"] and "not as a reply" in harness.telegram.toasts[0]


def test_a_link_in_the_words_above_a_part_does_not_open(harness: Harness) -> None:
    """They are cut, and a cut can make a link that nobody wrote."""
    number = harness.writes(MIRA, "look at https://ferry.au/" + "a" * 60)["message_id"]
    harness.claude.will(("nice", number))
    quiet(harness)
    assert '↩ to "look at https:// ferry. au/aaa' in harness.cards()[0]


def test_a_card_from_before_the_update_still_goes_out_as_it_was_shown(harness: Harness) -> None:
    """Then a card had one number, for its first message."""
    number = harness.writes(MIRA, "film?")["message_id"]
    harness.claude.will("loved it", "u?")
    quiet(harness)
    path = harness.data / f"chats/{MIRA}/state.json"
    state = json.loads(path.read_text())
    state["card"] |= {"reply_to": number}
    del state["card"]["since"]
    path.write_text(json.dumps(state))
    harness.start()
    harness.types("/inbox")
    harness.tap("Mira")
    assert harness.told[-1].startswith('New from Mira\nfilm?\n\nDraft for Mira\n\n↩ to "film?"\n')
    harness.tap("Send")
    assert harness.got() == ["loved it", "u?"] and replies_to(harness) == [number, None]


def test_the_longest_card_fits_in_one_message(harness: Harness) -> None:
    """All lines that a card can have, with the longest name and only emojis, which count twice."""
    replies = 30
    harness.connect(can_reply=True)
    harness.push("business_message", harness.message(MIRA, OWNER, sticker=sticker("cat", "😂")))
    body = harness.message(MIRA, MIRA, text="😂" * 500)
    body["chat"]["first_name"] = body["from"]["first_name"] = "M@" + "😂" * 62  # So the card also says which one it is.
    body["chat"]["username"] = "m" * 32
    harness.telegram.wrote_at[MIRA] = harness.now
    harness.push("business_message", body)
    harness.claude.will("a")
    quiet(harness)
    harness.telegram.goes = [Goes(False, TelegramUnknownError("x"))]
    harness.tap("Send")
    harness.connect()
    gone = TelegramRejectedError(400), TelegramNotReachedError("x"), FileTooLargeError("x")
    attached: list[bytes | BaseException] = [PDF, MP4, b"", *gone]  # Nobody is there to open the video.
    for number, content in enumerate(attached):
        file = harness.message(MIRA, MIRA, **harness.file(content, f"{number}.pdf"))
        harness.push("business_message", {**file, "chat": body["chat"], "from": body["from"]})
    room = (2900 - 40 * replies - 2 * (replies - 1)) // replies // 2
    its = {"sticker_reply_to": body["message_id"], "reaction": "❤", "react_to": body["message_id"]}
    harness.claude.will(*[("😂" * room, body["message_id"])] * replies, sticker="😂", **its)
    harness.push("business_message", {**body, "message_id": harness.telegram.next_id(), "text": "so?"})
    quiet(harness)
    card = harness.told[-1]
    assert harness.events("card_refused") == [] and len(harness.shown(max(harness.telegram.bot_chat))) == replies + 1
    for part in (
        "Look at the chat first",
        "right to reply is off",
        "Not seen: 1.",
        "sticker above",
        "React with",
        "fit here",
    ):
        assert part in card
    assert card.count("I couldn't open the file") == 5


# --- Copy to chat ---


def test_copy_types_the_draft_into_the_chat_of_someone_with_a_username(harness: Harness) -> None:
    harness.claude.will("yo & co", "u?")
    body = harness.message(MIRA, MIRA, text="hi")
    body["chat"]["username"] = "mira_t"
    harness.push("business_message", body)
    harness.settle()
    harness.wait(5)
    assert harness.button("Copy to chat")[1] == "tg://resolve?domain=mira_t&text=yo%20%26%20co%0A%0Au%3F"
    assert "Copy text" not in harness.labels()


def test_a_draft_that_is_too_long_for_the_link_is_only_copied(harness: Harness) -> None:
    harness.claude.will("😂" * 1000)
    body = harness.message(MIRA, MIRA, text="hi")
    body["chat"]["username"] = "mira_t"
    harness.push("business_message", body)
    harness.settle()
    harness.wait(5)
    assert "Copy to chat" not in harness.labels() and ("text_mention", "Mira") in harness.looks()
    harness.tap("Copy text")
    assert harness.told[-1] == ("😂" * 1000)


def test_without_a_username_the_button_only_copies_and_says_so(harness: Harness) -> None:
    harness.draft("yo", "u?")
    assert harness.button("Copy text")[1] == "yo\n\nu?" and "Copy to chat" not in harness.labels()
    assert ("text_mention", "Mira") in harness.looks()  # The name opens the chat.
    harness.draft("yes " * 100, text="hello?")
    harness.tap("Copy text")
    assert harness.told[-1] == ("yes " * 100).strip() and harness.got() == []
    harness.tap("Send")
    assert ("yes " * 100).strip() not in harness.told  # It went with the card.
