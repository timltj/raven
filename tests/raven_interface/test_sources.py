import pytest

from raven_interface.sources import names, without


@pytest.mark.parametrize(
    "text",
    [
        "Has a cat (the person wrote it, 24 Dec 2026, 5012, 5015)",
        "(5012)",
        "#5012",
        "_5012_",
        "5010-5013",
        "5010 – 5013",
        "message 5012.",
        "5012-3",
    ],
)
def test_a_line_names_its_messages(text: str) -> None:
    assert names(text, {1, 5012})


@pytest.mark.parametrize(
    ("text", "number"),
    [
        ("Has a cat (24 Dec 2026, 5015)", 2026),
        ("Has a cat (24 Dec 2026, 5015)", 24),
        ("since December 2026, or 2026-12-24", 2026),
        ("- [mira-2001](mira-2001.md)", 2001),
        ("15012, 50123", 5012),
        ("5010-5013", 5014),
        ("nothing", 5012),
    ],
)
def test_a_date_a_chat_and_a_longer_number_are_no_message(text: str, number: int) -> None:
    assert not names(text, {number})


def test_an_entry_goes_as_a_whole_and_all_others_stay_letter_for_letter() -> None:
    kept = "# Mira\n\n- Rows (5013)\n  on a lake\n"
    gone = "- Has a cat\n  called Biscuit\n  (the person wrote it, 5012)\n- Likes tea (5012)\nHas a dog\n(5012)\n"
    assert without(f"{kept}{gone}\nend", {5012}) == f"{kept}\nend"
    assert without(kept, {5012}) == kept and without("", {5012}) == ""
