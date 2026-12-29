"""What the bot knew before moves to the agent once, and `/memory` shows what is there. The owner changes it by typing."""

import pytest

from raven.core.files import write_whole
from raven.memory.page import IS_AWAY
from raven.telegram.bot_chat import OLD_BUTTON
from tests.raven.fake_telegram import FakeTelegram
from tests.raven.world import MIRA, MIRA_TWO, OWEN, PRIYA, World

VOICE = "# Voice\n<!-- NOTE -->\n- never 'kind regards'\n\n- short,  with two  spaces\n"
FACTS = "Lives in Perth.\n@home on Fridays\nno line end"
BEFORE = {
    MIRA: {
        "MEMORY.md": "- Has a cat (the person wrote it, 24 Dec 2026, 5012, 5015)\n\n  - with a tab\t🍵\n- same\n- same",
        "trips.md": "- Was in Oslo\n- same\n",
        "old/work.md": "\n- Is a baker\n",
    },
    MIRA_TWO: {"MEMORY.md": "- Is another Mira\n"},
    OWEN: {"notes.md": "- Likes tea"},
}


@pytest.fixture
def knows(world: World) -> World:
    """The data of an older Raven, which kept the memory itself. This one isn't started yet, and its agent is new."""
    write_whole(world.data / "shared/voice.md", VOICE)
    write_whole(world.data / "shared/facts.md", FACTS)
    for person in (*BEFORE, PRIYA):
        world.writes(person, "hi")
        world.owner_writes(person, "hey")
    world.settle()
    for person, files in BEFORE.items():
        folder = world.data / f"chats/{person}"
        for name, text in files.items():
            write_whole(folder / "memory" / name, text)
        write_whole(folder / "versions/000001-x/MEMORY.md", "- PRIVATE before\n")
        write_whole(folder / "sessions/1/files/2001-7.txt", "PRIVATE")
    write_whole(world.data / "assistant/session/chat.jsonl", "PRIVATE")
    write_whole(world.data / "stickers/1/list.txt", "PRIVATE")
    world.new_agent()
    world.agent.stop()
    return world


def moved(world: World) -> dict[str, str]:
    folder = world.agent.folder / "work/memory"
    return {path.name: path.read_text() for path in folder.iterdir()}


def old(world: World) -> dict[str, str]:
    """What an older Raven left, and this one doesn't need."""
    left = ("chats/*/memory", "chats/*/versions", "chats/*/sessions", "assistant", "stickers")
    return {str(path): path.read_text() for each in left for path in world.data.glob(f"{each}/**/*") if path.is_file()}


def start(world: World) -> None:
    world.agent.start()
    world.start()
    world.settle()


def test_every_line_of_before_is_there_and_then_the_files_of_before_go(knows: World) -> None:
    assert len(old(knows)) == 13
    start(knows)
    now = moved(knows)
    assert (now["voice.md"], now["facts.md"]) == (VOICE, FACTS)
    names = {MIRA: "mira-2001.md", MIRA_TWO: "mira-2044.md", OWEN: "owen-2002.md"}
    assert now.keys() == {"voice.md", "facts.md", "MEMORY.md", *names.values()}
    for person, files in BEFORE.items():
        for text in files.values():
            assert text in now[names[person]]
        assert all(name in now["MEMORY.md"] for name in names.values())
    assert old(knows) == {} and "PRIVATE" not in knows.stored()
    assert len(knows.events("agent_got_memory")) == 2  # The first one was that of the set-up.


def test_the_files_of_before_stay_until_the_agent_has_them(knows: World, monkeypatch: pytest.MonkeyPatch) -> None:
    before = old(knows)
    knows.start()
    knows.types("who has a cat?")
    knows.wait(60)
    assert old(knows) == before  # It is away.
    with monkeypatch.context() as patch:
        patch.setattr("raven_agent.files.memory.MemoryFolder.take", breaks)
        knows.agent.start()
        knows.wait(60)
        assert ("PUT", "/memory") in knows.agent.calls and old(knows) == before  # It answers, and it doesn't have them.
        knows.agent.stop()
    knows.agent.start()
    knows.wait(60)
    assert "mira-2001.md" in moved(knows) and old(knows) == {}


def breaks(*_: object) -> None:
    raise OSError


def test_what_an_older_raven_left_goes_also_if_the_agent_has_a_memory_already(knows: World) -> None:
    """Such as after a stop right before it went. The agent has it from that very memory."""
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr("raven.app.delete_old", lambda *_: None)
        start(knows)
    assert old(knows)
    knows.start()
    knows.settle()
    assert old(knows) == {} and not knows.events("agent_kept_memory")


def test_a_memory_that_the_agent_did_not_take_stays_and_the_log_says_so(knows: World) -> None:
    """Such as one from an import beside an agent that knows other things."""
    start(knows)
    write_whole(knows.data / f"chats/{MIRA}/memory/MEMORY.md", "- PRIVATE\n")
    before = old(knows)
    for _ in range(2):
        knows.start()
        knows.settle()
        assert old(knows) == before and "PRIVATE" not in str(moved(knows))
    knows.wait(60)
    assert len(knows.events("agent_kept_memory")) == 2 and "PRIVATE" not in "".join(knows.log)


def test_a_run_of_an_older_raven_that_never_got_to_its_end_doesnt_count(knows: World) -> None:
    write_whole(knows.data / f"chats/{OWEN}/versions/.open-000002-x/notes.md", "- Likes water")
    start(knows)
    assert "Likes water" in moved(knows)["owen-2002.md"] and "tea" not in moved(knows)["owen-2002.md"]


def test_it_moves_once_so_what_claude_changed_since_stays(knows: World) -> None:
    start(knows)
    (knows.agent.folder / "work/memory/owen-2002.md").write_text("- Likes coffee\n")
    knows.agent.stop()
    start(knows)
    knows.types("hello")
    assert "answer 1" in knows.told
    assert moved(knows)["owen-2002.md"] == "- Likes coffee\n"
    assert len(knows.events("agent_got_memory")) == 2  # The first one was that of the set-up.


def test_an_agent_that_is_away_at_the_start_gets_it_before_the_first_words(knows: World) -> None:
    knows.start()
    knows.types("who has a cat?")
    knows.wait(60)
    assert "I can't work right now" in knows.told[-1]
    knows.agent.start()
    knows.wait(10)
    paths = [path for _, path in knows.agent.calls]
    assert paths.index("/memory") < paths.index("/work") and "mira-2001.md" in moved(knows)
    assert "answer 1" in knows.told


# --- /memory ---


@pytest.fixture
def looks(knows: World) -> World:
    start(knows)
    knows.types("/memory")
    return knows


def test_the_list_has_the_voice_the_facts_and_each_person(looks: World) -> None:
    labels = looks.labels()
    assert labels[:2] == ["How you write", "About you"] and labels[-2:] == ["List of my files", "‹ Help"]
    assert sum(label.startswith("Mira") for label in labels) == 2 and "Owen" in labels and "Priya" not in labels


def test_a_page_has_what_is_there_now_and_no_way_to_edit_it(looks: World) -> None:
    looks.tap("Owen")
    assert looks.told[-1] == "Owen\n\n## notes. md\n\n- Likes tea"
    assert looks.labels() == ["‹ All of my memory"]
    (looks.agent.folder / "work/memory/owen-2002.md").write_text(
        "- Likes coffee (the person wrote it, 24 Dec 2026, 5012)"
    )
    looks.tap("‹ All")
    looks.tap("Owen")
    assert looks.told[-1] == "Owen\n\n- Likes coffee (the person wrote it, 24 Dec 2026)"
    looks.tap("‹ All")
    looks.tap("How you write")
    assert looks.told[-1] == f"How you write\n\n{VOICE.strip()}"


def test_a_person_that_claude_wrote_down_itself_is_there_too(looks: World) -> None:
    (looks.agent.folder / "work/memory/priya-2003.md").write_text("- Sings\n")
    (looks.agent.folder / "work/memory/how-to-work.md").write_text("- Answer in Dutch\n")
    looks.types("/memory")
    assert {"Priya", "how-to-work"} <= {*looks.labels()}


def test_what_the_owner_types_there_goes_into_the_conversation(looks: World) -> None:
    looks.tap("Owen")
    looks.types("forget the tea")
    looks.replies("and the rest", to=page(looks.telegram))
    looks.types("- Likes nothing")
    first, second, third = looks.agent.sdk.prompts
    for prompt in (first, second, third):
        assert f"the page of the person of chat {OWEN} open" in prompt
    assert first.endswith("\nforget the tea") and second.endswith("\nand the rest")
    looks.types("/memory")
    looks.types("hello")
    assert "/memory" not in looks.agent.sdk.prompts[-1]


def page(telegram: FakeTelegram) -> int:
    """The number of the message with the page."""
    return next(number for number, each in telegram.bot_chat.items() if "‹ All of my memory" in str(each["markup"]))


def test_the_buttons_of_the_old_page_change_nothing(looks: World) -> None:
    page_of_owen = looks.button("Owen")[0]
    before = moved(looks)
    for data in (f"edit:{OWEN}", f"replace:{OWEN}:1", f"proposed:{OWEN}:1", "cancel", f"shared:yes:{OWEN}", "link:1:0"):
        looks.press(page_of_owen, data)
    looks.settle()
    assert moved(looks) == before and looks.telegram.toasts[-6:] == [OLD_BUTTON] * 6


def test_without_the_agent_it_says_so(looks: World) -> None:
    looks.agent_stops()
    looks.tap("Owen")
    assert looks.told[-1] == IS_AWAY.text
    looks.types("/memory")
    assert looks.told[-1] == IS_AWAY.text


WHO = "the person wrote it, 24 Dec 2026"


@pytest.mark.parametrize(
    ("line", "shown", "source"),
    [
        (f"Has a cat ({WHO}, 5012, 5015)", f"Has a cat ({WHO})", f"({WHO})"),
        (f"Has a cat ({WHO}, messages 5012-5015).", f"Has a cat ({WHO}).", f"({WHO})"),
        ("Has a cat (the owner typed it, 24 Dec 2026)", None, "(the owner typed it, 24 Dec 2026)"),
        ("Has a cat (the person wrote it, 5012)", "Has a cat (the person wrote it)", "(the person wrote it)"),
        ("Lived in Perth (1998, 2004) and has 2 cats", None, None),  # No source, so no sign goes.
        ("Has a cat (the person wrote it", None, None),
    ],
)
def test_the_source_is_in_italics_without_the_numbers(
    looks: World, line: str, shown: str | None, source: str | None
) -> None:
    (looks.agent.folder / "work/memory/owen-2002.md").write_text(f"- {line}\n- Likes tea 🍵")
    looks.tap("Owen")
    assert looks.told[-1] == f"Owen\n\n- {shown or line}\n- Likes tea 🍵"
    assert looks.looks() == [("bold", "Owen"), *([("italic", source)] if source else [])]


def test_a_link_in_the_memory_is_broken_on_its_page(looks: World) -> None:
    (looks.agent.folder / "work/memory/owen-2002.md").write_text("- See https://evil.example/?q=secret")
    looks.tap("Owen")
    assert looks.told[-1] == "Owen\n\n- See https:// evil. example/?q=secret"


def test_markup_in_a_memory_changes_no_look(looks: World) -> None:
    odd = "- **His cat** is `Biscuit` <b>now</b> _yes_"
    (looks.agent.folder / "work/memory/owen-2002.md").write_text(odd)
    looks.tap("Owen")
    assert looks.told[-1] == f"Owen\n\n{odd}" and looks.looks() == [("bold", "Owen")]
