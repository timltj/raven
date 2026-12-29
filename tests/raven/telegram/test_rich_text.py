"""A styled text: parts with a look, which Telegram gets as places in a text and never as markup."""

from raven.telegram.pagination import pages
from raven.telegram.rich_text import (
    RichText,
    block,
    bold,
    italic,
    lines,
    mention,
    paragraphs,
    plain,
    quote,
    struck,
    title,
)

Look = list[tuple[str, str]]


def looks(text: RichText) -> Look:
    """Each part with a look, cut out of the text as Telegram does it."""
    raw = text.text.encode("utf-16-le")
    return [
        (each["type"], raw[each["offset"] * 2 : (each["offset"] + each["length"]) * 2].decode("utf-16-le"))
        for each in text.entities
    ]


def test_each_part_has_its_look_and_an_emoji_before_it_moves_nothing() -> None:
    text = paragraphs(
        lines(title("Hi 🐱"), "plain 👩‍🚀 " + bold("bold") + " and " + italic("italic")),
        quote("a\nb"),
        struck("done"),
        block("print(1)", "python"),
    )
    assert text.text == "Hi 🐱\nplain 👩‍🚀 bold and italic\n\na\nb\n\ndone\n\nprint(1)"
    assert looks(text) == [
        ("bold", "Hi 🐱"),
        ("bold", "bold"),
        ("italic", "italic"),
        ("blockquote", "a\nb"),
        ("strikethrough", "done"),
        ("pre", "print(1)"),
    ]
    assert text.entities[-1]["language"] == "python"


def test_a_look_can_have_another_one_in_it() -> None:
    text = title("Draft for " + mention("Mira", 2001))
    assert looks(text) == [("bold", "Draft for Mira"), ("text_mention", "Mira")]


def test_markup_in_a_text_stays_as_it_is() -> None:
    odd = "*a* _b_ `c` ~d~ <b>e</b> [f](tg://user?id=1) \\*"
    assert (plain(odd).text, plain(odd).entities) == (odd, [])
    assert looks(bold(odd)) == [("bold", odd)]


def test_what_is_empty_leaves_no_look_and_no_gap() -> None:
    assert paragraphs(title("A"), "", bold(""), None, "b").text == "A\n\nb"
    assert not bold("") and bold("").entities == []


def test_a_long_text_keeps_its_looks_on_every_page() -> None:
    text = lines(*(bold(f"n{number}") + " " + italic("why " * 200) for number in range(12)), italic("x" * 5000))
    found = pages(text)
    assert len(found) > 2
    assert "".join("".join(page.text.split()) for page in found) == "".join(text.text.split())
    assert [part for page in found for kind, part in looks(page) if kind == "bold"] == [
        f"n{each}" for each in range(12)
    ]
    assert "".join(part for page in found for kind, part in looks(page) if kind == "italic").count("x") == 5000
