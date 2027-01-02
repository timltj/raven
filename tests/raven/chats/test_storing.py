"""What is stored of a chat, what never is, and what is removed first."""

import json

import pytest

from tests.raven.fake_telegram import OWNER
from tests.raven.harness import MIRA, OWEN, PRIYA, Harness


def lines(harness: Harness, person: int = MIRA) -> list[str]:
    path = harness.data / f"chats/{person}/history.jsonl"
    return [json.loads(line)["text"] for line in path.read_text().splitlines()]


def test_groups_and_telegrams_own_account_and_the_owner_themselves_are_skipped(harness: Harness) -> None:
    group = harness.message(-100, MIRA, text="hidden in a group")
    group["chat"]["type"] = "group"
    harness.push("business_message", group)
    harness.writes(777000, "hidden login code 12345")
    harness.owner_writes(OWNER, "hidden note to myself")
    harness.settle()
    harness.wait(20)
    assert harness.claude.requests == [] and "hidden" not in harness.stored()
    assert [line.split("why=")[1] for line in harness.events("message_skipped")] == [
        "group",
        "service",
        "saved_messages",
    ]


def test_bots_are_skipped_also_if_the_owner_wrote_first(harness: Harness) -> None:
    """Their message doesn't say that the other side is a bot. A bot's username does, and so does its first answer."""
    body = harness.message(OWEN, OWNER, text="hidden one")
    body["chat"]["username"] = "ShopBot"
    harness.push("business_message", body)
    harness.owner_writes(MIRA, "hidden two")
    answer = harness.message(MIRA, MIRA, text="hidden three")
    answer["from"]["is_bot"] = True
    harness.push("business_message", answer)
    harness.settle()
    assert "hidden" not in harness.stored() and list((harness.data / "chats").iterdir()) == []


def test_phone_numbers_emails_and_surnames_are_removed_before_storage(harness: Harness) -> None:
    harness.writes(MIRA, "im mira Testsurname, call +47 9123 4567 or 91234567, or m.t@mail.com. free 27.12.2026 at 730")
    harness.settle()
    for private in ("9123 4567", "91234567", "m.t@mail.com", "Testsurname"):
        assert private not in harness.stored()
    assert "im mira [surname removed]" in lines(harness)[0] and "free 27.12.2026 at 730" in lines(harness)[0]


def test_a_surname_is_removed_in_any_case_and_in_parts(harness: Harness) -> None:
    body = harness.message(MIRA, MIRA, text="its testsurname here, or TESTSURNAME wei ling. mira says hi")
    body["chat"]["last_name"] = body["from"]["last_name"] = "Mira Testsurname-Wei Ling"
    harness.push("business_message", body)
    harness.settle()
    assert "testsurname" not in harness.stored().lower() and "ling" not in lines(harness)[0].lower()
    assert "mira says hi" in lines(harness)[0]  # Her first name stays.


def test_the_owners_surname_is_removed_when_someone_else_writes_it(harness: Harness) -> None:
    """Also before they have written anything themselves: the connection says it."""
    harness.writes(MIRA, "hello mr ownsurname")
    harness.settle()
    assert "ownsurname" not in harness.stored().lower()


def test_what_the_owner_types_loses_them_too_also_after_a_restart(harness: Harness) -> None:
    harness.draft("yo")
    harness.start()
    harness.agent.hold()
    harness.replies("say hi to ms Testsurname, 91234567")
    assert "say hi to ms [surname removed], [number removed]" in harness.stored()
    assert "Testsurname" not in harness.stored() + str(harness.agent.sdk.prompts)


def test_a_phone_number_in_a_name_is_removed(harness: Harness) -> None:
    body = harness.message(MIRA, MIRA, text="hi")
    body["chat"]["first_name"] = body["from"]["first_name"] = "Mira 91234567"
    harness.push("business_message", body)
    harness.settle()
    assert "91234567" not in harness.stored()


@pytest.mark.parametrize("number", ["9123 - 4567", "(47) 9123.4567"])
def test_a_phone_number_is_removed_however_it_is_written(harness: Harness, number: str) -> None:
    harness.writes(MIRA, f"its {number} ok")
    harness.settle()
    assert lines(harness) == ["its [number removed] ok"]


@pytest.mark.parametrize("text", ["2026-12-27 to 2026-12-31", "$150-200"])
def test_dates_and_prices_stay(harness: Harness, text: str) -> None:
    harness.writes(MIRA, f"its {text} ok")
    harness.settle()
    assert lines(harness) == [f"its {text} ok"]


def test_content_that_is_no_text_has_a_label(harness: Harness) -> None:
    harness.push("business_message", harness.message(MIRA, MIRA, photo=[{}], caption="look"))
    harness.push("business_message", harness.message(MIRA, MIRA, sticker={"emoji": "😄"}))
    harness.push("business_message", harness.message(MIRA, MIRA, something_new={}))
    harness.settle()
    assert lines(harness) == ["[photo] look", "[sticker 😄]", "[a message that I can't read]"]


def test_only_the_latest_messages_stay_and_the_oldest_go_several_at_once(harness: Harness) -> None:
    """If one went with each new one, no draft in a full chat would begin like the one before, and each would cost the whole
    chat again."""
    harness.settings = {"MESSAGES_KEPT": "20"}
    harness.start()
    first = []
    for number in range(24):
        harness.owner_writes(MIRA, f"message {number}")
        harness.settle()
        assert len(lines(harness)) <= 20 and lines(harness)[-1] == f"message {number}"
        first.append(lines(harness)[0])
    assert first == ["message 0"] * 20 + ["message 3"] * 3 + ["message 6"]


def test_there_is_no_database_and_only_the_owners_account_can_open_the_files(harness: Harness) -> None:
    harness.draft("yo")
    names = {path.name for path in harness.data.iterdir()}
    assert names == {"agent", "app.json", "chats", "history", "shared", "traces.json"}
    assert {path.name for path in (harness.data / f"chats/{MIRA}").iterdir()} >= {"history.jsonl", "state.json"}
    for path in (harness.data / "chats", harness.data / f"chats/{MIRA}", harness.data / f"chats/{MIRA}/history.jsonl"):
        assert path.stat().st_mode & 0o077 == 0


def test_an_edit_and_a_deletion_count_at_once(harness: Harness) -> None:
    first, second = harness.writes(MIRA, "seven?"), harness.writes(MIRA, "at the pool")
    harness.settle()
    harness.edits(first, "eight?")
    harness.deletes(second)
    harness.settle()
    assert lines(harness) == ["eight?"] and "seven" not in harness.stored() and "pool" not in harness.stored()


def test_with_the_last_message_of_a_chat_its_folder_and_its_card_go(harness: Harness) -> None:
    body = harness.writes(MIRA, "hi")
    harness.settle()
    harness.wait(5)
    assert harness.cards()
    harness.deletes(body)
    harness.settle()
    assert list((harness.data / "chats").iterdir()) == [] and harness.cards() == [] and harness.events("chat_deleted")


def named(harness: Harness, person: int, first: str, username: str) -> None:
    body = harness.message(person, person, text="hi")
    for each in (body["chat"], body["from"]):
        each.update(first_name=first, username=username)
    harness.push("business_message", body)
    harness.settle()
    harness.wait(5)


def test_a_username_is_only_for_the_owner_and_never_for_claude(harness: Harness) -> None:
    """It can have the surname in it. Who has no usable first name is "Someone" for Claude."""
    named(harness, MIRA, "🦊", "mira_testsurname")
    named(harness, OWEN, "Zed", "zed_one")
    named(harness, PRIYA, "Zed", "zed_two")
    assert harness.claude.requests[0].data["person"] == "Someone" and harness.asked(0) == [("person", "hi")]
    harness.types("who is there?")
    sdk = harness.agent.sdk
    given = str([(each.data, each.instructions) for each in sdk.sides if each.data] + sdk.prompts)
    given += "".join(path.read_text() for path in (harness.data / "history").iterdir())
    assert "Zed" in given and "testsurname" not in given and "zed_" not in given
    # The owner sees both marks, so they know whom a card is about.
    told = "\n".join(harness.told)
    assert "Someone (@mira_testsurname, …01)" in told and "Zed (@zed_two, …03)" in told
    assert harness.button("Copy to chat")[1].startswith("tg://resolve?domain=zed_two&")


def test_a_surname_is_removed_beside_an_underscore_or_a_digit(harness: Harness) -> None:
    """File names are often written like that."""
    harness.writes(MIRA, "Mira_Testsurname2.pdf")
    harness.settle()
    assert "[surname removed]" in lines(harness)[0] and "testsurname" not in harness.stored().lower()


def test_a_typed_surname_before_a_full_stop_is_no_address(harness: Harness) -> None:
    harness.writes(MIRA, "hi")
    harness.types("i met testsurname.is he ok")
    assert "testsurname" not in harness.stored().lower()
