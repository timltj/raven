"""The owner types to the bot, and the agent answers: both are real, over the real interface."""

import pytest

from raven.agent.health import IS_AWAY, STOPS_ALL
from raven.conversation.conversation import DECLINED, FAILED, FRESH, PROXY_REFUSED
from raven.core.events import Why
from tests.raven.cards import card
from tests.raven.fake_sdk import Call
from tests.raven.fake_telegram import OWNER
from tests.raven.made_up_files import PNG
from tests.raven.stop import Stop
from tests.raven.world import MIRA, World, until

HOUR = 60 * 60


def typing(world: World) -> int:
    return sum(method == "sendChatAction" for method, _ in world.telegram.calls)


def test_what_the_owner_types_goes_to_the_agent_and_its_answer_hangs_on_it(world: World) -> None:
    world.agent.sdk.will("Ben can't come.")
    number = world.types("can ben come?")
    assert world.told == ["Ben can't come."]
    assert world.telegram.bot_chat[max(world.telegram.bot_chat)]["reply_to"] == number
    assert world.agent.sdk.prompts == ["[Sat 26 Dec 2026, 14:00]\ncan ben come?"]


def test_the_conversation_goes_on_after_a_night_and_after_a_restart_of_each_one(world: World) -> None:
    world.types("one")
    world.wait(12 * HOUR)
    world.types("two")
    world.start()
    world.types("three")
    world.agent.stop()
    world.agent.start()
    world.types("four")
    [session] = world.agent.sdk.sessions.values()
    assert [each.split("\n")[-1] for each in session] == ["one", "two", "three", "four"]


def test_the_owner_answers_a_card_and_can_ask_about_that_answer_for_ever(world: World) -> None:
    """The case for which there is one conversation: also after a quiet night, and after a restart of each of the two."""
    sdk, asked = world.agent.sdk, ["what did I just tell her?", "and what was it?", "say it again", "once more"]
    world.draft("sure, 7", text="dinner at 7?")
    sdk.will([card(world, MIRA, "make it 8, I'm late"), "Done, 8."])
    world.replies("no, 8, I'm late")
    world.tap("Send")
    assert world.got() == ["make it 8, I'm late"]
    assert "make it 8" in (world.data / f"history/{MIRA}.jsonl").read_text()  # Where Claude can read it.
    world.types(asked[0])
    world.go("2026-12-27 08:00")
    world.types(asked[1])
    world.start()
    world.types(asked[2])
    world.agent_stops()
    world.agent.start()
    world.wait(10)
    world.types(asked[3])
    [session] = sdk.sessions.values()  # Claude has all of it each time.
    assert session == sdk.prompts and [each.split("\n")[-1] for each in session] == ["no, 8, I'm late", *asked]
    assert "sure, 7" in session[0] and f"The owner sent the card for chat {MIRA}." in session[1]
    assert "sent the card" not in "".join(session[2:])
    assert [each.goes_on for each in sdk.clients] == [False, True] and world.got() == ["make it 8, I'm late"]


def test_new_starts_a_new_conversation_and_deletes_the_old_one(world: World) -> None:
    world.types("one")
    world.types("/clear")
    assert world.told == [FRESH] and world.agent.sdk.sessions == {} and world.telegram.typed == {}
    world.types("two")
    assert "one" not in str(world.agent.sdk.sessions)


def test_what_comes_after_new_belongs_to_the_new_conversation(world: World) -> None:
    """All of it is there at once, as after a time without internet."""
    for text in ("one", "/clear", "two"):
        world.tell_bot(text)
    world.settle()
    [session] = world.agent.sdk.sessions.values()
    assert [each.split("\n")[-1] for each in session] == ["two"]


def test_a_reply_to_an_answer_and_one_to_a_card_go_on_there(world: World) -> None:
    world.types("one")
    world.replies("and two?")
    assert len(world.agent.sdk.prompts) == 2
    world.draft()
    world.replies("shorter")
    assert len(world.agent.sdk.prompts) == 3 and len(world.agent.sdk.sides) == 1


def test_while_it_works_the_owner_sees_typing_and_the_chats_go_on(world: World) -> None:
    world.agent.hold()
    world.types("one")
    before = typing(world)
    world.draft()
    world.wait(5)
    assert typing(world) > before and world.cards()
    assert "answer 1" not in world.told
    world.agent_goes_on()
    world.settle()
    assert "answer 1" in world.told
    before = typing(world)
    world.wait(60)
    assert typing(world) == before


def test_words_during_an_answer_go_to_the_agent_at_once(world: World) -> None:
    world.agent.sdk.takes_in = True
    world.agent.hold()
    world.types("one")
    world.types("two")
    until(lambda: len(world.agent.sdk.prompts) == 2)
    world.agent_goes_on()
    world.settle()
    assert world.told == ["answer 1"]  # One answer to both.


# --- the agent is away ---


def test_the_owner_hears_once_that_it_is_away_and_gets_the_answer_later(world: World) -> None:
    world.agent_stops()
    world.types("one")
    world.wait(20)
    assert world.told == []  # A restart is no news.
    world.wait(20)
    assert world.told == [IS_AWAY.text]
    world.types("two")
    world.start()  # Not again after a restart of the bot.
    for _ in range(5):
        world.wait(HOUR)
    assert world.told == [IS_AWAY.text] and len(world.events("agent_away")) == 1
    world.agent.start()
    world.wait(10)
    assert world.told == ["answer 1", "answer 2"] and len(world.events("agent_back")) == 1


def test_the_owner_hears_it_too_if_only_people_write(world: World) -> None:
    world.agent_stops()
    world.writes(MIRA, "how was ur day")
    world.settle()
    for _ in range(5):
        world.wait(20)
    assert world.told == [IS_AWAY.text] and len(world.events("agent_away")) == 1
    world.types("/status")
    assert world.told[-1] == IS_AWAY.text
    world.agent.start()
    world.wait(10)
    world.wait(10)
    assert len(world.cards()) == 1 and len(world.events("agent_back")) == 1
    world.types("/status")
    assert IS_AWAY.text not in world.told and world.told[-1].startswith("All good")


def test_status_says_that_the_agent_is_away_also_if_nothing_has_asked_it_yet(world: World) -> None:
    world.agent_stops()
    world.types("/status")
    assert world.told == [IS_AWAY.text]


def test_an_agent_that_stops_in_the_middle_answers_when_it_is_back_and_only_once(world: World) -> None:
    world.agent.hold()
    world.types("one")
    world.agent_stops()
    world.settle()
    world.agent.sdk.holds = False
    world.agent.start()
    world.wait(10)
    assert world.told == ["answer 2"]


def test_a_bot_that_stops_in_the_middle_gets_the_same_answer(world: World) -> None:
    world.agent.hold()
    world.types("one")
    world.start()
    world.settle()
    world.agent_goes_on()
    world.settle()
    assert world.told == ["answer 1"] and len(world.agent.sdk.prompts) == 1


@pytest.mark.parametrize("after", [False, True])
def test_a_stop_of_the_bot_at_any_moment_loses_nothing_and_does_nothing_twice(
    world: World, stop: Stop, after: bool
) -> None:
    for nth in range(1, 40):
        before = len(world.agent.sdk.prompts)
        stop.happened = False
        stop.at_write(nth, after)
        world.types("one")
        if not stop.happened:
            break
        stop.restart()
        world.wait(10)
        assert len(world.agent.sdk.prompts) == before + 1, nth
        assert f"answer {before + 1}" in world.told, nth
    assert nth > 5  # The words, their end, what is shown, and what the agent can forget.


def test_the_agent_forgets_what_the_bot_has(world: World) -> None:
    world.types("PRIVATE")
    world.wait(5)
    assert list((world.agent.folder / "jobs").iterdir()) == []
    assert "PRIVATE" not in (world.data / "agent/state.json").read_text()


# --- the errors ---


@pytest.mark.parametrize(
    ("fields", "text"),
    [({"is_error": True, "api_error_status": 400}, FAILED), ({"stop_reason": "refusal"}, DECLINED)],
)
def test_an_error_about_these_words_is_said_and_that_is_all(world: World, fields: dict[str, object], text: str) -> None:
    world.agent.sdk.will(fields)
    world.types("one")
    assert world.told == [text]
    world.types("two")
    assert world.told == [text, "answer 2"]


def test_at_the_limit_of_the_plan_the_words_wait_and_come_again_by_themselves(world: World) -> None:
    world.agent.sdk.will({"is_error": True, "api_error_status": 429})
    world.types("one")
    assert world.told == [STOPS_ALL[Why.PLAN_LIMIT].told.text]
    world.wait(5 * 60)
    assert world.told == ["answer 2"]


def test_words_that_met_the_limit_together_all_come_again(world: World) -> None:
    sdk = world.agent.sdk
    sdk.takes_in = True
    world.agent.hold()
    world.types("one")
    world.types("two")
    until(lambda: len(sdk.prompts) == 2)
    sdk.ends_with = {"is_error": True, "api_error_status": 429}
    world.agent_goes_on()
    world.settle()
    sdk.ends_with = {}
    world.wait(5 * 60)
    assert [each.split("\n")[-1] for each in sdk.prompts] == ["one", "two", "one", "two"]


# --- what the owner sees ---


def test_a_long_answer_comes_in_several_messages_and_none_is_cut(world: World) -> None:
    parts = [f"{number} " + "word 😀 " * 150 for number in range(12)]
    world.agent.sdk.will("\n\n".join(parts))
    world.types("tell me all")
    assert len(world.told) > 2 and all(len(each.encode("utf-16-le")) <= 2 * 4096 for each in world.told)
    assert "".join("".join(world.told).split()) == "".join("".join(parts).split())


LINK = "https://example.com/a?b=c"


def test_a_link_that_the_owner_typed_stays_whole_in_an_answer_and_has_no_preview(world: World) -> None:
    world.agent.sdk.will(f"See {LINK}", f"Again {LINK}")
    world.types(f"what is {LINK}?")
    world.start()
    world.types("again")
    assert world.told == [f"See {LINK}", f"Again {LINK}"] and not world.events("link_broken")
    sent = [params for method, params in world.telegram.calls if method == "sendMessage"]
    assert all(each["link_preview_options"] == {"is_disabled": True} for each in sent if each["chat_id"] == OWNER)


def test_a_link_that_only_claude_wrote_cannot_open_in_an_answer(world: World) -> None:
    """A planted instruction can make Claude put private words into an address."""
    world.writes(MIRA, "look at https://shop.example/cat")
    world.settle()
    world.agent.sdk.will("https://shop.example/cat and https://shop.example/cat/PRIVATE and evil.com/PRIVATE")
    world.types("what did she send?")
    assert world.told[-1] == "https://shop.example/cat and https:// shop. example/cat/PRIVATE and evil. com/PRIVATE"
    [line] = world.events("link_broken")
    assert "count=2" in line


def test_a_link_that_the_web_gave_opens_until_new(world: World) -> None:
    search = Call("WebSearch", {"query": "tea"}, f'Links: [{{"url":"{LINK}"}}]')
    world.agent.sdk.will([search, f"See {LINK}"], f"Again {LINK}", f"Still {LINK}")
    world.types("tea?")
    world.types("again")
    assert world.told == [f"See {LINK}", f"Again {LINK}"]
    world.types("/clear")
    world.types("and now?")
    assert "Still" in world.told[-1] and LINK not in world.told[-1]


# --- what the owner replies to ---


def test_a_reply_to_any_message_goes_there_with_that_message_as_a_quote(world: World) -> None:
    prompts = world.agent.sdk.prompts
    world.draft("sure, 7")
    old = max(world.telegram.bot_chat)
    text = world.telegram.bot_chat[old]["text"]
    world.writes(MIRA, "or 8? <b>")
    world.settle()
    world.wait(5)
    world.go("2026-12-26 21:00")
    digest = next(number for number, each in world.telegram.bot_chat.items() if each["text"].startswith("Today"))
    world.replies("who first?", to=digest)
    assert prompts[-1].endswith("\nwho first?") and "Today" in prompts[-1].splitlines()[-2]
    world.telegram.bot_chat.setdefault(old, {"text": text, "markup": {}, "entities": []})  # It couldn't be deleted.
    world.replies("why 7?", to=old)
    assert "sure, 7" in prompts[-1].splitlines()[-2] and len(prompts) == 2
    world.replies("tell me more")  # To the answer.
    assert "answer" in prompts[-1].splitlines()[-2]
    world.types("/status")
    world.replies("is that bad?")
    assert "All good" in prompts[-1].splitlines()[-2]
    world.tell_bot("+61 412 345 678 is his")
    world.settle()
    world.replies("whose?", to=max(world.telegram.typed))
    assert prompts[-1].splitlines()[-1] == "whose?" and "412 345" not in "".join(prompts)


def test_a_photo_as_a_reply_to_a_card_goes_there_with_the_card(world: World) -> None:
    world.draft("sure, 7")
    its = max(world.telegram.bot_chat)
    world.gives_file(PNG, caption="this one", reply_to_message={"message_id": its})
    [prompt] = world.agent.sdk.prompts
    assert "sure, 7" in prompt and "get_file" in prompt and prompt.endswith("\nthis one")


def test_words_quoted_from_an_older_message_count_for_the_traces(world: World) -> None:
    """Nobody knows whose they are. So if any chat loses a message, that trace goes too."""
    world.types("hi")
    world.replies("what is this?", to=world.telegram.next_id())
    assert world.bot.parts.conversation._state.now.reads == []
    world.types("/status")
    world.replies("what is this?")
    assert world.bot.parts.conversation._state.now.reads == ["all"]


def test_the_owner_hears_that_the_proxy_refused_it_and_what_helps(world: World) -> None:
    world.agent.sdk.will({"is_error": True, "api_error_status": 451})
    world.types("one")
    assert world.told == [PROXY_REFUSED] and "/clear" in PROXY_REFUSED


def test_a_private_detail_that_the_owner_types_goes_nowhere(world: World) -> None:
    world.writes(MIRA, "hi")
    world.settle()
    world.types("call mira testsurname on +61 412 345 678")
    assert "testsurname" not in str(world.agent.sdk.prompts).lower() and "412 345 678" not in world.stored()


def test_the_address_of_a_page_that_the_owner_types_stays_whole(world: World) -> None:
    address = "https://news.example/a/61412345678?by=testsurname"
    world.writes(MIRA, "hi")
    world.settle()
    world.types(f"what does {address} say about testsurname?")
    asked = str(world.agent.sdk.prompts)
    assert address in asked and "about testsurname" not in asked


@pytest.mark.parametrize(
    ("typed", "private"),
    [
        ("call 9123 4567.sg/x", "4567"),
        ("i met testsurname.is he ok", "testsurname"),
        ("tel://91234567 or me.91234567@news.au", "91234567"),
        ("mail me@evil.au", "me@evil"),
    ],
)
def test_a_private_detail_that_looks_like_an_address_goes_nowhere_too(world: World, typed: str, private: str) -> None:
    world.writes(MIRA, "hi")
    world.settle()
    world.types(typed)
    assert private not in f"{world.agent.sdk.prompts}{world.stored()}"


def test_the_log_has_no_word_of_it(world: World) -> None:
    world.agent.sdk.will("PRIVATE answer")
    world.types("PRIVATE words")
    assert world.events("agent_asked") and world.events("agent_answered")
    assert "PRIVATE" not in "".join(world.log)
