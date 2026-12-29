"""What is stored of a chat, what never is, and what is removed first."""

import json

import pytest

from tests.raven.fake_telegram import OWNER
from tests.raven.world import MIRA, OWEN, PRIYA, World


def lines(world: World, person: int = MIRA) -> list[str]:
    path = world.data / f"chats/{person}/history.jsonl"
    return [json.loads(line)["text"] for line in path.read_text().splitlines()]


def test_groups_and_telegrams_own_account_and_the_owner_themselves_are_skipped(world: World) -> None:
    group = world.message(-100, MIRA, text="hidden in a group")
    group["chat"]["type"] = "group"
    world.push("business_message", group)
    world.writes(777000, "hidden login code 12345")
    world.owner_writes(OWNER, "hidden note to myself")
    world.settle()
    world.wait(20)
    assert world.claude.requests == [] and "hidden" not in world.stored()
    assert [line.split("why=")[1] for line in world.events("message_skipped")] == ["group", "service", "saved_messages"]


def test_bots_are_skipped_also_if_the_owner_wrote_first(world: World) -> None:
    """Their message doesn't say that the other side is a bot. A bot's username does, and so does its first answer."""
    body = world.message(OWEN, OWNER, text="hidden one")
    body["chat"]["username"] = "ShopBot"
    world.push("business_message", body)
    world.owner_writes(MIRA, "hidden two")
    answer = world.message(MIRA, MIRA, text="hidden three")
    answer["from"]["is_bot"] = True
    world.push("business_message", answer)
    world.settle()
    assert "hidden" not in world.stored() and list((world.data / "chats").iterdir()) == []


def test_phone_numbers_emails_and_surnames_are_removed_before_storage(world: World) -> None:
    world.writes(MIRA, "im mira Testsurname, call +47 9123 4567 or 91234567, or m.t@mail.com. free 27.12.2026 at 730")
    world.settle()
    for private in ("9123 4567", "91234567", "m.t@mail.com", "Testsurname"):
        assert private not in world.stored()
    assert "im mira [surname removed]" in lines(world)[0] and "free 27.12.2026 at 730" in lines(world)[0]


def test_a_surname_is_removed_in_any_case_and_in_parts(world: World) -> None:
    body = world.message(MIRA, MIRA, text="its testsurname here, or TESTSURNAME wei ling. mira says hi")
    body["chat"]["last_name"] = body["from"]["last_name"] = "Mira Testsurname-Wei Ling"
    world.push("business_message", body)
    world.settle()
    assert "testsurname" not in world.stored().lower() and "ling" not in lines(world)[0].lower()
    assert "mira says hi" in lines(world)[0]  # Her first name stays.


def test_the_owners_surname_is_removed_when_someone_else_writes_it(world: World) -> None:
    """Also before they have written anything themselves: the connection says it."""
    world.writes(MIRA, "hello mr ownsurname")
    world.settle()
    assert "ownsurname" not in world.stored().lower()


def test_what_the_owner_types_loses_them_too_also_after_a_restart(world: World) -> None:
    world.draft("yo")
    world.start()
    world.agent.hold()
    world.replies("say hi to ms Testsurname, 91234567")
    assert "say hi to ms [surname removed], [number removed]" in world.stored()
    assert "Testsurname" not in world.stored() + str(world.agent.sdk.prompts)


def test_a_phone_number_in_a_name_is_removed(world: World) -> None:
    body = world.message(MIRA, MIRA, text="hi")
    body["chat"]["first_name"] = body["from"]["first_name"] = "Mira 91234567"
    world.push("business_message", body)
    world.settle()
    assert "91234567" not in world.stored()


@pytest.mark.parametrize("number", ["9123 - 4567", "9123/4567", "+47-9123-4567", "(47) 9123.4567"])
def test_a_phone_number_is_removed_however_it_is_written(world: World, number: str) -> None:
    world.writes(MIRA, f"its {number} ok")
    world.settle()
    assert lines(world) == ["its [number removed] ok"]


@pytest.mark.parametrize("text", ["27/12/2026 19:30", "2026-12-27 to 2026-12-31", "2019-2023", "$150-200"])
def test_dates_and_prices_stay(world: World, text: str) -> None:
    world.writes(MIRA, f"its {text} ok")
    world.settle()
    assert lines(world) == [f"its {text} ok"]


def test_content_that_is_no_text_has_a_label(world: World) -> None:
    world.push("business_message", world.message(MIRA, MIRA, photo=[{}], caption="look"))
    world.push("business_message", world.message(MIRA, MIRA, sticker={"emoji": "😄"}))
    world.push("business_message", world.message(MIRA, MIRA, something_new={}))
    world.settle()
    assert lines(world) == ["[photo] look", "[sticker 😄]", "[a message that I can't read]"]


def test_the_latest_200_messages_stay(world: World) -> None:
    for number in range(203):
        world.owner_writes(MIRA, f"message {number}")
    for _ in range(3):
        world.settle()
    assert len(lines(world)) == 200 and lines(world)[0] == "message 3"


def test_there_is_no_database_and_only_the_owners_account_can_open_the_files(world: World) -> None:
    world.draft("yo")
    names = {path.name for path in world.data.iterdir()}
    assert names == {"agent", "app.json", "chats", "history", "shared", "traces.json"}
    assert {path.name for path in (world.data / f"chats/{MIRA}").iterdir()} >= {"history.jsonl", "state.json"}
    for path in (world.data / "chats", world.data / f"chats/{MIRA}", world.data / f"chats/{MIRA}/history.jsonl"):
        assert path.stat().st_mode & 0o077 == 0


def test_an_edit_and_a_deletion_count_at_once(world: World) -> None:
    first, second = world.writes(MIRA, "seven?"), world.writes(MIRA, "at the pool")
    world.settle()
    world.edits(first, "eight?")
    world.deletes(second)
    world.settle()
    assert lines(world) == ["eight?"] and "seven" not in world.stored() and "pool" not in world.stored()


def test_with_the_last_message_of_a_chat_its_folder_and_its_card_go(world: World) -> None:
    body = world.writes(MIRA, "hi")
    world.settle()
    world.wait(5)
    assert world.cards()
    world.deletes(body)
    world.settle()
    assert list((world.data / "chats").iterdir()) == [] and world.cards() == [] and world.events("chat_deleted")


def named(world: World, person: int, first: str, username: str) -> None:
    body = world.message(person, person, text="hi")
    for each in (body["chat"], body["from"]):
        each.update(first_name=first, username=username)
    world.push("business_message", body)
    world.settle()
    world.wait(5)


@pytest.mark.parametrize("first", ["", ".", "🦊", "91234567"])
def test_a_username_is_only_for_the_owner_and_never_for_claude(world: World, first: str) -> None:
    """It can have the surname in it. Who has no usable first name is "Someone" for Claude."""
    named(world, MIRA, first, "mira_testsurname")
    named(world, OWEN, "Zed", "zed_one")
    named(world, PRIYA, "Zed", "zed_two")
    assert world.claude.requests[0].data["person"] == "Someone" and world.asked(0) == [("person", "hi")]
    world.types("who is there?")
    sdk = world.agent.sdk
    given = str([(each.data, each.instructions) for each in sdk.sides if each.data] + sdk.prompts)
    given += "".join(path.read_text() for path in (world.data / "history").iterdir())
    assert "Zed" in given and "testsurname" not in given and "zed_" not in given
    # The owner sees both marks, so they know whom a card is about.
    told = "\n".join(world.told)
    assert "Someone (@mira_testsurname, …01)" in told and "Zed (@zed_two, …03)" in told
    assert world.button("Copy to chat")[1].startswith("tg://resolve?domain=zed_two&")


@pytest.mark.parametrize("text", ["Mira_Testsurname_homework.pdf", "mira_testsurname2", "2027_TESTSURNAME"])
def test_a_surname_is_removed_beside_an_underscore_or_a_digit(world: World, text: str) -> None:
    """File names are often written like that."""
    world.writes(MIRA, text)
    world.settle()
    assert "[surname removed]" in lines(world)[0] and "testsurname" not in world.stored().lower()


@pytest.mark.parametrize("text", ["i met testsurname.is he ok", "ask testsurname.so we know"])
def test_a_typed_surname_before_a_full_stop_is_no_address(world: World, text: str) -> None:
    world.writes(MIRA, "hi")
    world.types(text)
    assert "testsurname" not in world.stored().lower()
