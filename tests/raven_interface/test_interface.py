"""The form of what goes over the line, as both sides read it."""

import json

import pytest
from pydantic import ValidationError

from raven_interface.events import EVENT, End, Reason, Text
from raven_interface.work import WORK, NewConversation, Words, new_id


def test_work_and_events_name_their_kind_and_come_back_as_they_were() -> None:
    words = Words(id=new_id(), at=1798272000, text="and the other one?")
    assert json.loads(words.model_dump_json())["kind"] == "words"
    assert WORK.validate_json(words.model_dump_json()) == words
    end = End(text="yes", why=Reason.STOPPED, cost=0.01)
    assert EVENT.validate_json(end.model_dump_json()) == end


def test_an_event_is_always_one_line() -> None:
    assert "\n" not in Text(text="one\ntwo\u2028three").model_dump_json()


@pytest.mark.parametrize("wrong", ["../state", "", "A" * 32, "0" * 31, f"{'0' * 32}\n"])
def test_an_id_can_never_be_a_path(wrong: str) -> None:
    with pytest.raises(ValidationError):
        NewConversation(id=wrong)
