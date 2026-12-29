"""What goes out after a tap on Send: exactly what the card shows, once, and in that chat only.

The fixture checks one more thing in every test: a person gets nothing that no tapped card showed.
"""

import json

import pytest

from raven.telegram.api import FileTooLarge, TelegramNotReached, TelegramRejected, TelegramUnknown
from tests.raven.fake_telegram import OWNER, Goes
from tests.raven.made_up_files import MP4, PDF, photo
from tests.raven.stickers.test_stickers import sticker
from tests.raven.stop import Stop
from tests.raven.world import MIRA, OWEN, STRANGER, World

OLD = "This card is old, so I sent nothing."
HOUR = 3600


def test_a_tap_sends_each_bubble_as_a_message_and_the_card_goes(world: World) -> None:
    world.draft("pretty good haha 😂", "u?")
    assert world.got() == []
    world.tap("Send")
    assert world.got() == ["pretty good haha 😂", "u?"]
    assert world.cards() == [] and world.telegram.toasts == ["Sent."]
    assert list(world.telegram.people) == [MIRA]


# --- a tap that sends nothing ---


def test_a_second_tap_sends_nothing(world: World) -> None:
    world.draft("yo")
    send = world.button("Send")
    world.press(*send)
    world.press(*send)
    world.settle()
    world.press(*send)
    world.settle()
    assert world.got() == ["yo"]
    assert world.telegram.toasts == ["Sent.", OLD, OLD]
    assert "why=old_card" in world.events("send_refused")[0]


def test_an_old_card_sends_nothing(world: World) -> None:
    world.draft("one")
    old = world.button("Send")
    world.draft("two", text="hello?")
    world.press(*old)
    world.settle()
    assert world.got() == [] and world.telegram.toasts == [OLD] and world.cards() == ["Draft for Mira\n\ntwo"]


def test_a_card_from_before_a_stop_sends_nothing_if_a_newer_one_is_there(world: World, stop: Stop) -> None:
    """The app stopped after Telegram had the card, and before its number was on the disk. Then there are two."""
    stop.after_call("sendMessage", nth=1)
    world.draft("yo")
    first = world.button("Send")
    stop.restart()
    assert len(world.cards()) == 2
    world.press(*first)
    world.settle()
    assert world.got() == [] and world.telegram.toasts == [OLD]


@pytest.mark.parametrize("change", ["new", "edit", "delete", "owner"])
def test_a_tap_after_the_chat_changed_sends_nothing(world: World, change: str) -> None:
    first = world.writes(MIRA, "seven?")
    world.draft("sure", text="ok?")
    send = world.button("Send")
    if change == "new":
        world.writes(MIRA, "wait, no")
    elif change == "edit":
        world.edits(first, "eight?")
    elif change == "delete":
        world.deletes(first)
    else:
        world.owner_writes(MIRA, "cannot")
    world.press(*send)  # In the same batch, and the card is still there.
    world.settle()
    assert world.got() == []
    assert world.telegram.toasts[0] == OLD if change == "owner" else "chat has changed" in world.telegram.toasts[0]


def test_a_tap_never_reaches_another_chat(world: World) -> None:
    """The data of a button names a chat. It counts only if this message is the card of that chat."""
    world.draft("for mira")
    card, _ = world.button("Send")
    world.draft("for owen", person=OWEN)
    world.press(card, f"send:{OWEN}")
    world.settle()
    assert world.telegram.people == {} and world.telegram.toasts == [OLD]
    world.press(card, f"send:{MIRA}")
    world.settle()
    assert world.got() == ["for mira"] and world.got(OWEN) == []


def test_only_the_owners_tap_sends(world: World) -> None:
    world.draft("yo")
    world.press(*world.button("Send"), sender=STRANGER)
    world.settle()
    assert world.got() == [] and world.telegram.toasts == []


def test_only_a_draft_can_be_sent(world: World) -> None:
    world.claude.will_ask("Free on Sat?")
    world.writes(MIRA, "hey")
    world.settle()
    world.wait(5)
    assert "Send" not in world.labels()
    world.press(max(world.telegram.bot_chat), f"send:{MIRA}")
    world.settle()
    assert world.got() == [] and world.telegram.toasts == [OLD]


# --- a card without Send ---


def test_without_the_right_to_reply_the_card_has_no_send_and_says_why(world: World) -> None:
    world.connect()
    world.draft("yo")
    assert "Send" not in world.labels() and "Copy text" in world.labels()
    assert "the right to reply is off" in world.cards()[0]


def test_send_goes_and_comes_with_the_right(world: World) -> None:
    world.draft("yo")
    send = world.button("Send")
    world.connect()
    world.press(*send)
    world.settle()
    assert world.got() == [] and "right to reply is off" in world.telegram.toasts[0]
    assert "Send" not in world.labels() and "right to reply is off" in world.cards()[0]
    world.connect(connection="conn-new", can_reply=True)
    world.settle()
    assert world.cards() == ["Draft for Mira\n\nyo"]
    world.tap("Send")
    assert world.got() == ["yo"]
    assert world.telegram.people[MIRA][0]["business_connection_id"] == "conn-new"


def test_a_disconnected_bot_offers_no_send(world: World) -> None:
    world.draft("yo")
    world.connect(enabled=False, can_reply=True)
    world.settle()
    assert "Send" not in world.labels() and "disconnected" in world.cards()[0]


def test_send_goes_a_day_after_the_last_message_of_the_person(world: World) -> None:
    world.draft("yo")
    send = world.button("Send")
    world.wait(23 * HOUR)
    assert "Send" in world.labels()
    world.wait(HOUR)
    assert "Send" not in world.labels() and "24 hours" in world.cards()[0]
    world.press(*send)
    world.settle()
    assert world.got() == [] and "24 hours" in world.telegram.toasts[0]
    assert "why=too_late" in world.events("send_refused")[0]


# --- mark as read ---


def test_the_chat_is_marked_as_read_after_a_send_and_at_no_other_time(world: World) -> None:
    world.writes(MIRA, "yo")
    world.draft("hey", text="u there?")
    newest = world.telegram.newest[MIRA]
    world.replies("shorter")
    assert world.telegram.read == []
    world.tap("Send")
    world.wait(60)
    assert world.telegram.read == [(MIRA, newest)] and world.events("chat_read")


def test_without_the_right_to_read_a_send_still_works(world: World) -> None:
    world.connect(can_reply=True)
    world.draft("hey")
    world.tap("Send")
    assert world.got() == ["hey"] and world.telegram.toasts == ["Sent."]
    assert "readBusinessMessage" not in [method for method, _ in world.telegram.calls]


def test_a_chat_that_cannot_be_marked_as_read_changes_nothing_else(world: World) -> None:
    world.draft("hey")
    world.telegram.fail["readBusinessMessage"] = TelegramUnknown("x")
    world.tap("Send")
    assert world.got() == ["hey"] and world.cards() == [] and world.telegram.toasts == ["Sent."]
    assert world.events("read_failed")


# --- parts that reply to a message ---


def replies_to(world: World) -> list[int | None]:
    """Which message each one that she got replies to."""
    return [each.get("reply_to_message", {}).get("message_id") for each in world.telegram.people[MIRA]]


def quiet(world: World) -> None:
    world.settle()
    world.wait(5)


def test_each_part_replies_to_its_own_message_as_the_card_shows_it(world: World) -> None:
    film = world.writes(MIRA, "did you like the film?")["message_id"]
    time = world.writes(MIRA, "also what time tmr")["message_id"]
    world.claude.will("sorry, long day", ("loved it", film), ("7?", time), "u?")
    quiet(world)
    [card] = world.cards()
    assert card.startswith('Draft for Mira\n\nsorry, long day\n\n↩ to "did you like the film?"\nloved it\n\n')
    assert card.endswith('\n\nloved it\n\n↩ to "also what time tmr"\n7?\n\nu?'[2:])
    world.tap("Send")
    assert world.got() == ["sorry, long day", "loved it", "7?", "u?"]
    assert replies_to(world) == [None, film, time, None] and world.telegram.toasts == ["Sent."]


def test_a_sticker_can_reply_to_a_message_too(world: World) -> None:
    world.push("business_message", world.message(MIRA, OWNER, sticker=sticker("cat", "😂")))
    fell = world.writes(MIRA, "i fell over")["message_id"]
    world.claude.will("nooo", sticker="😂", sticker_reply_to=fell)
    quiet(world)
    assert world.cards()[0].endswith('nooo\n\n↩ to "i fell over"\nThen the sticker above.')
    world.tap("Send")
    assert len(world.got()) == 2 and replies_to(world) == [None, fell]


def test_a_reply_to_an_attachment_shows_its_label_and_a_long_message_only_its_start(world: World) -> None:
    pictures = world.sends_file(MIRA, photo("LINE"))["message_id"]
    long = world.writes(MIRA, "so  then\nwe " + "walked " * 30)["message_id"]
    world.claude.will(("cute", pictures), ("wow", long))
    quiet(world)
    assert '↩ to "[photo]"\ncute' in world.cards()[0]
    assert '↩ to "so then we walked walked walked walked walked walked walked…"\nwow' in world.cards()[0]


def test_a_part_can_reply_to_a_message_of_the_owner(world: World) -> None:
    """Telegram allows it, and the owner does so to add something."""
    own = world.owner_writes(MIRA, "7 works")["message_id"]
    world.claude.will(("make that 8", own))
    world.writes(MIRA, "ok!")
    quiet(world)
    assert world.cards() == ['Draft for Mira\n\n↩ to "7 works"\nmake that 8']
    world.tap("Send")
    assert replies_to(world) == [own]


def test_a_number_that_is_no_message_of_the_chat_gives_a_normal_message(world: World) -> None:
    other = world.owner_writes(OWEN, "hi")["message_id"]
    own = world.writes(MIRA, "hi")["message_id"]
    world.claude.will(("yo", other), ("sup", own), ("u?", -1))
    quiet(world)
    assert world.cards() == ['Draft for Mira\n\nyo\n\n↩ to "hi"\nsup\n\nu?']
    world.tap("Send")
    assert replies_to(world) == [None, own, None]


def test_the_rest_after_a_failure_keeps_its_replies(world: World) -> None:
    first, second = (world.writes(MIRA, text)["message_id"] for text in ("film?", "food?"))
    world.claude.will(("yes", first), ("dimsum", second), "u?")
    quiet(world)
    world.telegram.goes = [Goes(), Goes(False, TelegramRejected(429))]
    world.tap("Send")
    assert world.cards()[0].endswith('This is the rest.\n\n↩ to "food?"\ndimsum\n\nu?')
    world.tap("Send")
    assert world.got() == ["yes", "dimsum", "u?"] and replies_to(world) == [first, second, None]


def test_the_owner_hears_if_telegram_left_out_a_reply(world: World) -> None:
    """It does so by itself if the answered message is gone, and no setting stops it."""
    number = world.writes(MIRA, "did you like it?")["message_id"]
    world.claude.will(("loved it", number))
    quiet(world)
    world.telegram.goes = [Goes(as_reply=False)]
    world.tap("Send")
    assert world.got() == ["loved it"] and "not as a reply" in world.telegram.toasts[0]


def test_a_link_in_the_words_above_a_part_does_not_open(world: World) -> None:
    """They are cut, and a cut can make a link that nobody wrote."""
    number = world.writes(MIRA, "look at https://ferry.au/" + "a" * 60)["message_id"]
    world.claude.will(("nice", number))
    quiet(world)
    assert '↩ to "look at https:// ferry. au/aaa' in world.cards()[0]


def test_claude_hears_what_each_part_of_the_card_replies_to(world: World) -> None:
    number = world.writes(MIRA, "film?")["message_id"]
    world.claude.will("hey", ("loved it", number))
    quiet(world)
    world.replies("shorter")
    parts = f'[{{"text": "hey"}}, {{"text": "loved it", "reply_to": {number}}}]'
    assert parts in world.agent.sdk.prompts[-1]


@pytest.mark.parametrize("only_sticker", [False, True])
def test_a_card_from_before_the_update_still_goes_out_as_it_was_shown(world: World, only_sticker: bool) -> None:
    """Then a card had one number, for its first message."""
    number = world.writes(MIRA, "film?")["message_id"]
    world.claude.will("loved it", "u?")
    quiet(world)
    path = world.data / f"chats/{MIRA}/state.json"
    state = json.loads(path.read_text())
    state["card"] |= {"reply_to": number}
    del state["card"]["since"]
    if only_sticker:
        its = {"id": "id-dog", "file": "same-dog", "emoji": "🐶"}
        state["card"] |= {"bubbles": [], "sticker": its, "message": None}
    path.write_text(json.dumps(state))
    world.start()
    world.types("/inbox")
    world.tap("Mira")
    assert world.told[-1].startswith('New from Mira\nfilm?\n\nDraft for Mira\n\n↩ to "film?"\n')
    world.tap("Send")
    assert world.got() == (["id-dog"] if only_sticker else ["loved it", "u?"])
    assert replies_to(world) == ([number] if only_sticker else [number, None])


def test_a_draft_that_leaves_no_room_for_the_rest_of_the_card_is_no_answer(world: World) -> None:
    for bubbles, fits in ((["x" * 2900], True), (["x" * 2901], False), (["x" * 1450, "x" * 1450], False)):
        world.claude.will(*bubbles)
        world.writes(MIRA, "so?")
        world.settle()
        world.wait(5)
        assert bool(world.cards()) is fits and bool(world.events("run_failed")) is not fits
        world.owner_writes(MIRA, "later")
        world.settle()


@pytest.mark.parametrize("replies", [1, 30])
def test_the_longest_card_fits_in_one_message(world: World, replies: int) -> None:
    """All lines that a card can have, with the longest name and only emojis, which count twice."""
    world.connect(can_reply=True)
    world.push("business_message", world.message(MIRA, OWNER, sticker=sticker("cat", "😂")))
    body = world.message(MIRA, MIRA, text="😂" * 500)
    body["chat"]["first_name"] = body["from"]["first_name"] = "M@" + "😂" * 62  # So the card also says which one it is.
    body["chat"]["username"] = "m" * 32
    world.telegram.wrote_at[MIRA] = world.now
    world.push("business_message", body)
    world.claude.will("a")
    quiet(world)
    world.telegram.goes = [Goes(False, TelegramUnknown("x"))]
    world.tap("Send")
    world.connect()
    gone = TelegramRejected(400), TelegramNotReached("x"), FileTooLarge("x")
    attached: list[bytes | BaseException] = [PDF, MP4, b"", *gone]  # Nobody is there to open the video.
    for number, content in enumerate(attached):
        file = world.message(MIRA, MIRA, **world.file(content, f"{number}.pdf"))
        world.push("business_message", {**file, "chat": body["chat"], "from": body["from"]})
    room = (2900 - 40 * replies - 2 * (replies - 1)) // replies // 2
    its = {"sticker_reply_to": body["message_id"], "reaction": "❤", "react_to": body["message_id"]}
    world.claude.will(*[("😂" * room, body["message_id"])] * replies, sticker="😂", **its)
    world.push("business_message", {**body, "message_id": world.telegram.next_id(), "text": "so?"})
    quiet(world)
    card = world.told[-1]
    assert world.events("card_refused") == [] and len(world.shown(max(world.telegram.bot_chat))) == replies + 1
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


def test_copy_types_the_draft_into_the_chat_of_someone_with_a_username(world: World) -> None:
    world.claude.will("yo & co", "u?")
    body = world.message(MIRA, MIRA, text="hi")
    body["chat"]["username"] = "mira_t"
    world.push("business_message", body)
    world.settle()
    world.wait(5)
    assert world.button("Copy to chat")[1] == "tg://resolve?domain=mira_t&text=yo%20%26%20co%0A%0Au%3F"
    assert "Copy text" not in world.labels()


def test_a_draft_that_is_too_long_for_the_link_is_only_copied(world: World) -> None:
    world.claude.will("😂" * 1000)
    body = world.message(MIRA, MIRA, text="hi")
    body["chat"]["username"] = "mira_t"
    world.push("business_message", body)
    world.settle()
    world.wait(5)
    assert "Copy to chat" not in world.labels() and ("text_mention", "Mira") in world.looks()
    world.tap("Copy text")
    assert world.told[-1] == ("😂" * 1000)


def test_without_a_username_the_button_only_copies_and_says_so(world: World) -> None:
    world.draft("yo", "u?")
    assert world.button("Copy text")[1] == "yo\n\nu?" and "Copy to chat" not in world.labels()
    assert ("text_mention", "Mira") in world.looks()  # The name opens the chat.
    world.draft("yes " * 100, text="hello?")
    world.tap("Copy text")
    assert world.told[-1] == ("yes " * 100).strip() and world.got() == []
    world.tap("Send")
    assert ("yes " * 100).strip() not in world.told  # It went with the card.


def test_claude_does_not_learn_the_owners_style_from_a_draft_that_was_sent(world: World) -> None:
    world.draft("yo")
    world.tap("Send")
    world.draft("again", text="hey")
    assert ("owner, not their words", "yo") in world.asked()
