"""The owner types to the bot, and the agent answers: both are real, over the real interface."""

import pytest

from raven.agent.health import IS_AWAY, STOPS_ALL
from raven.conversation.conversation import FAILED, FRESH, PROXY_REFUSED
from raven.core.events import Why
from tests.raven.cards import card
from tests.raven.fake_sdk import Call
from tests.raven.fake_telegram import OWNER
from tests.raven.harness import MIRA, Harness, until

HOUR = 60 * 60


def typing(harness: Harness) -> int:
    return sum(method == "sendChatAction" for method, _ in harness.telegram.calls)


def test_what_the_owner_types_goes_to_the_agent_and_its_answer_hangs_on_it(harness: Harness) -> None:
    harness.agent.sdk.will("Ben can't come.")
    number = harness.types("can ben come?")
    assert harness.told == ["Ben can't come."]
    assert harness.telegram.bot_chat[max(harness.telegram.bot_chat)]["reply_to"] == number
    assert harness.agent.sdk.prompts == ["[Sat 26 Dec 2026, 14:00]\ncan ben come?"]


def test_the_owner_answers_a_card_and_can_ask_about_that_answer_for_ever(harness: Harness) -> None:
    """The case for which there is one conversation: also after a quiet night, and after a restart of each of the two."""
    sdk, asked = harness.agent.sdk, ["what did I just tell her?", "and what was it?", "say it again", "once more"]
    harness.draft("sure, 7", text="dinner at 7?")
    sdk.will([card(harness, MIRA, "make it 8, I'm late"), "Done, 8."])
    harness.replies("no, 8, I'm late")
    harness.tap("Send")
    assert harness.got() == ["make it 8, I'm late"]
    assert "make it 8" in (harness.data / f"history/{MIRA}.jsonl").read_text()  # Where Claude can read it.
    harness.types(asked[0])
    harness.go("2026-12-27 08:00")
    harness.types(asked[1])
    harness.start()
    harness.types(asked[2])
    harness.agent_stops()
    harness.agent.start()
    harness.wait(10)
    harness.types(asked[3])
    [session] = sdk.sessions.values()  # Claude has all of it each time.
    assert session == sdk.prompts and [each.split("\n")[-1] for each in session] == ["no, 8, I'm late", *asked]
    assert "sure, 7" in session[0] and f"The owner sent the card for chat {MIRA}." in session[1]
    assert "sent the card" not in "".join(session[2:])
    assert [each.goes_on for each in sdk.clients] == [False, True] and harness.got() == ["make it 8, I'm late"]


def test_new_starts_a_new_conversation_and_deletes_the_old_one(harness: Harness) -> None:
    harness.types("one")
    harness.types("/clear")
    assert harness.told == [FRESH] and harness.agent.sdk.sessions == {} and harness.telegram.typed == {}
    harness.types("two")
    assert "one" not in str(harness.agent.sdk.sessions)


def test_while_it_works_the_owner_sees_typing_and_the_chats_go_on(harness: Harness) -> None:
    harness.agent.hold()
    harness.types("one")
    before = typing(harness)
    harness.draft()
    harness.wait(5)
    assert typing(harness) > before and harness.cards()
    assert "answer 1" not in harness.told
    harness.agent_goes_on()
    harness.settle()
    assert "answer 1" in harness.told
    before = typing(harness)
    harness.wait(60)
    assert typing(harness) == before


def test_words_during_an_answer_go_to_the_agent_at_once(harness: Harness) -> None:
    harness.agent.sdk.takes_in = True
    harness.agent.hold()
    harness.types("one")
    harness.types("two")
    until(lambda: len(harness.agent.sdk.prompts) == 2)
    harness.agent_goes_on()
    harness.settle()
    assert harness.told == ["answer 1"]  # One answer to both.


# --- the agent is away ---


def test_the_owner_hears_once_that_it_is_away_and_gets_the_answer_later(harness: Harness) -> None:
    harness.agent_stops()
    harness.types("one")
    harness.wait(20)
    assert harness.told == []  # A restart is no news.
    harness.wait(20)
    assert harness.told == [IS_AWAY.text]
    harness.types("two")
    harness.start()  # Not again after a restart of the bot.
    for _ in range(5):
        harness.wait(HOUR)
    assert harness.told == [IS_AWAY.text] and len(harness.events("agent_away")) == 1
    harness.agent.start()
    harness.wait(10)
    assert harness.told == ["answer 1", "answer 2"] and len(harness.events("agent_back")) == 1


def test_the_owner_hears_it_too_if_only_people_write(harness: Harness) -> None:
    harness.agent_stops()
    harness.writes(MIRA, "how was ur day")
    harness.settle()
    for _ in range(5):
        harness.wait(20)
    assert harness.told == [IS_AWAY.text] and len(harness.events("agent_away")) == 1
    harness.types("/status")
    assert harness.told[-1] == IS_AWAY.text
    harness.agent.start()
    harness.wait(10)
    harness.wait(10)
    assert len(harness.cards()) == 1 and len(harness.events("agent_back")) == 1
    harness.types("/status")
    assert IS_AWAY.text not in harness.told and harness.told[-1].startswith("All good")


def test_the_agent_forgets_what_the_bot_has(harness: Harness) -> None:
    harness.types("PRIVATE")
    harness.wait(5)
    assert list((harness.agent.folder / "jobs").iterdir()) == []
    assert "PRIVATE" not in (harness.data / "agent/state.json").read_text()


# --- the errors ---


@pytest.mark.parametrize(
    ("fields", "text"),
    [
        ({"is_error": True, "api_error_status": 400}, FAILED),
        ({"is_error": True, "api_error_status": 451}, PROXY_REFUSED),
    ],
)
def test_an_error_about_these_words_is_said_and_that_is_all(
    harness: Harness, fields: dict[str, object], text: str
) -> None:
    harness.agent.sdk.will(fields)
    harness.types("one")
    assert harness.told == [text]
    harness.types("two")
    assert harness.told == [text, "answer 2"]


def test_at_the_limit_of_the_plan_the_words_wait_and_come_again_by_themselves(harness: Harness) -> None:
    harness.agent.sdk.will({"is_error": True, "api_error_status": 429})
    harness.types("one")
    assert harness.told == [STOPS_ALL[Why.PLAN_LIMIT].told.text]
    harness.wait(5 * 60)
    assert harness.told == ["answer 2"]


# --- what the owner sees ---


def test_a_long_answer_comes_in_several_messages_and_none_is_cut(harness: Harness) -> None:
    parts = [f"{number} " + "word 😀 " * 150 for number in range(12)]
    harness.agent.sdk.will("\n\n".join(parts))
    harness.types("tell me all")
    assert len(harness.told) > 2 and all(len(each.encode("utf-16-le")) <= 2 * 4096 for each in harness.told)
    assert "".join("".join(harness.told).split()) == "".join("".join(parts).split())


LINK = "https://example.com/a?b=c"


def test_a_link_that_the_owner_typed_stays_whole_in_an_answer_and_has_no_preview(harness: Harness) -> None:
    harness.agent.sdk.will(f"See {LINK}", f"Again {LINK}")
    harness.types(f"what is {LINK}?")
    harness.start()
    harness.types("again")
    assert harness.told == [f"See {LINK}", f"Again {LINK}"] and not harness.events("link_broken")
    sent = [params for method, params in harness.telegram.calls if method == "sendMessage"]
    assert all(each["link_preview_options"] == {"is_disabled": True} for each in sent if each["chat_id"] == OWNER)


def test_a_link_that_only_claude_wrote_cannot_open_in_an_answer(harness: Harness) -> None:
    """A planted instruction can make Claude put private words into an address."""
    harness.writes(MIRA, "look at https://shop.example/cat")
    harness.settle()
    harness.agent.sdk.will("https://shop.example/cat and https://shop.example/cat/PRIVATE and evil.com/PRIVATE")
    harness.types("what did she send?")
    assert harness.told[-1] == "https://shop.example/cat and https:// shop. example/cat/PRIVATE and evil. com/PRIVATE"
    [line] = harness.events("link_broken")
    assert "count=2" in line


def test_a_link_that_the_web_gave_opens_until_new(harness: Harness) -> None:
    search = Call("WebSearch", {"query": "tea"}, f'Links: [{{"url":"{LINK}"}}]')
    harness.agent.sdk.will([search, f"See {LINK}"], f"Again {LINK}", f"Still {LINK}")
    harness.types("tea?")
    harness.types("again")
    assert harness.told == [f"See {LINK}", f"Again {LINK}"]
    harness.types("/clear")
    harness.types("and now?")
    assert "Still" in harness.told[-1] and LINK not in harness.told[-1]


# --- what the owner replies to ---


def test_a_reply_to_any_message_goes_there_with_that_message_as_a_quote(harness: Harness) -> None:
    prompts = harness.agent.sdk.prompts
    harness.draft("sure, 7")
    old = max(harness.telegram.bot_chat)
    text = harness.telegram.bot_chat[old]["text"]
    harness.writes(MIRA, "or 8? <b>")
    harness.settle()
    harness.wait(5)
    harness.go("2026-12-26 21:00")
    digest = next(number for number, each in harness.telegram.bot_chat.items() if each["text"].startswith("Today"))
    harness.replies("who first?", to=digest)
    assert prompts[-1].endswith("\nwho first?") and "Today" in prompts[-1].splitlines()[-2]
    harness.telegram.bot_chat.setdefault(old, {"text": text, "markup": {}, "entities": []})  # It couldn't be deleted.
    harness.replies("why 7?", to=old)
    assert "sure, 7" in prompts[-1].splitlines()[-2] and len(prompts) == 2
    harness.replies("tell me more")  # To the answer.
    assert "answer" in prompts[-1].splitlines()[-2]
    harness.types("/status")
    harness.replies("is that bad?")
    assert "All good" in prompts[-1].splitlines()[-2]
    harness.tell_bot("+61 412 345 678 is his")
    harness.settle()
    harness.replies("whose?", to=max(harness.telegram.typed))
    assert prompts[-1].splitlines()[-1] == "whose?" and "412 345" not in "".join(prompts)


def test_words_quoted_from_an_older_message_count_for_the_traces(harness: Harness) -> None:
    """Nobody knows whose they are. So if any chat loses a message, that trace goes too."""
    harness.types("hi")
    harness.replies("what is this?", to=harness.telegram.next_id())
    assert harness.bot.parts.conversation._state.now.reads == []
    harness.types("/status")
    harness.replies("what is this?")
    assert harness.bot.parts.conversation._state.now.reads == ["all"]


def test_the_address_of_a_page_that_the_owner_types_stays_whole(harness: Harness) -> None:
    address = "https://news.example/a/61412345678?by=testsurname"
    harness.writes(MIRA, "hi")
    harness.settle()
    harness.types(f"what does {address} say about testsurname?")
    asked = str(harness.agent.sdk.prompts)
    assert address in asked and "about testsurname" not in asked


@pytest.mark.parametrize(
    ("typed", "private"),
    [
        ("call 9123 4567.sg/x", "4567"),
        ("mail me@evil.au/x", "me@evil"),
    ],
)
def test_a_private_detail_that_looks_like_an_address_goes_nowhere_too(
    harness: Harness, typed: str, private: str
) -> None:
    harness.writes(MIRA, "hi")
    harness.settle()
    harness.types(typed)
    assert private not in f"{harness.agent.sdk.prompts}{harness.stored()}"
