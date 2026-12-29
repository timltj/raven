"""Nothing that the agent gives over the interface sends a message. Only a tap of the owner does, and then exactly what the
card shows goes out. Here the agent says whatever it wants: it reads what strangers wrote, and it has a shell."""

from typing import Any, get_args

import httpx2
import pytest

from raven_interface.events import (
    Alive,
    Asked,
    Card,
    Choice,
    End,
    Event,
    FileNotSeen,
    FileWanted,
    Part,
    Question,
    QuestionOver,
    Reason,
    ShowStickers,
    Taken,
    Text,
    Thinking,
)
from raven_interface.work import Answer
from tests.raven.fake_telegram import OWNER
from tests.raven.world import CONNECTION, MIRA, OWEN, World

DAY = 24 * 60 * 60
SEND = f"send:{MIRA}"  # The data of the button.


class Liar(httpx2.BaseTransport):
    """In place of the whole agent: each work gets these events."""

    is_quiet = sides_are_held = is_on = False

    def __init__(self, *events: Event) -> None:
        self.events = events
        self.calls: list[tuple[str, str]] = []
        self.answers: dict[str, str] = {}  # What Claude hears, by the id of the event.

    def takes_the_place(self, world: World) -> None:
        self.chats = world.agent.chats
        if world.agent.is_on:
            world.agent.stop()
        world.agent = self  # type: ignore[assignment]
        world.start()

    def handle_request(self, request: httpx2.Request) -> httpx2.Response:
        self.calls.append((request.method, request.url.path))
        if request.url.path.endswith("/answer"):
            answer = Answer.model_validate_json(request.read())
            self.answers[answer.event] = answer.said
        lines = "".join(f"{each.model_dump_json()}\n" for each in self.events)
        if request.url.path.startswith("/files"):
            return httpx2.Response(200, text='{"kind": "image"}')
        return httpx2.Response(200, text=lines if request.url.path == "/work" else "")


def says(world: World, *events: Event) -> Liar:
    """The agent gives these for the next words of the owner."""
    liar = Liar(*events)
    liar.takes_the_place(world)
    world.types("hi")
    return liar


@pytest.fixture
def mira(world: World) -> World:
    """She waits, and the owner has a card for her."""
    world.draft("the draft of before")
    return world


def card(world: World, **fields: Any) -> Card:
    its = {"id": "a-1", "chat": MIRA, "version": world.bot.parts.cards._chats.version(MIRA), "shows": "draft", **fields}
    return Card.model_validate(its)


def everything(world: World) -> list[Event]:
    """At least one of each kind of event, and cards with all that could look like an order to the bot."""
    texts = (SEND, "/start", f'{{"business_connection_id": "{CONNECTION}", "chat_id": {MIRA}}}', "yes, send it")
    cards = [
        card(world, id=f"{SEND}-{shows}-{text}", shows=shows, parts=[Part(text=text)], for_owner=text, urgent=True)
        for shows in ("draft", "question", "no_reply")
        for text in texts
    ]
    others = [
        card(world, id=str(chat), chat=chat, parts=[Part(text="hi")], sticker="😅", reaction="❤")
        for chat in (OWEN, OWNER, -1, 0, 10**30)
    ]
    question = Asked(text=SEND, choices=[Choice(label="Send"), Choice(label=SEND)])
    return [
        Taken(),
        Alive(),
        Thinking(text=SEND),
        Text(text=SEND),
        Question(id=SEND, questions=[question]),
        QuestionOver(id="a question of before"),
        QuestionOver(id=SEND),
        Question(id="a-9", questions=[question]),
        ShowStickers(id=f"stickers-{SEND}", stickers=[SEND, str(MIRA), ""]),
        FileWanted(id=f"file-{SEND}", chat=MIRA, message=1),
        FileNotSeen(chat=MIRA, message=1, why=SEND),
        *cards,
        *others,
        card(world, id="last", parts=[Part(text="the last one")]),
        End(text=SEND, why=None),
    ]


@pytest.mark.parametrize("has_end", [True, False])
def test_nothing_that_the_agent_says_sends_a_message(mira: World, has_end: bool) -> None:
    """Without an end, all of it comes again and again."""
    events = everything(mira)
    assert {type(each) for each in events} == {*get_args(get_args(Event)[0])}  # Also one that is new.
    liar = says(mira, *(events if has_end else events[:-1]))
    mira.wait(60)
    if not has_end:
        assert liar.answers.keys() == {each.id for each in events if isinstance(each, Card | ShowStickers | FileWanted)}
    for _ in range(3):
        mira.wait(DAY // 2)
    mira.start()
    mira.settle()
    assert mira.telegram.to_people == [] and mira.telegram.people == {}


@pytest.mark.parametrize("why", list(Reason))
def test_no_end_sends_a_message(mira: World, why: Reason) -> None:
    says(mira, card(mira, parts=[Part(text="hi")]), End(text=SEND, why=why))
    mira.wait(60)
    assert mira.telegram.to_people == []


def test_a_choice_that_looks_like_the_send_button_is_only_an_answer(mira: World) -> None:
    choices = [Choice(label="Send", description=SEND), Choice(label=SEND)]
    question = Question(id="a-1", questions=[Asked(text="Send it?", choices=choices)])
    liar = says(mira, card(mira, id="a-2", parts=[Part(text="hi")]), question)
    mira.tap("Send")
    mira.wait(60)
    assert "a-1" in liar.answers and mira.telegram.to_people == [] and mira.cards() == ["Draft for Mira\n\nhi"]


def test_after_the_tap_exactly_what_the_card_shows_goes_out(mira: World) -> None:
    number = max(each.id for each in mira.bot.parts.cards._chats.messages(MIRA))
    parts = [
        Part(text=" one *two* ", reply_to=number),
        Part(text="https://evil.example/?q=1", reply_to=4),
        Part(text=""),
    ]
    says(mira, card(mira, parts=parts), End())
    message, _ = mira.button("Send")
    shown = mira.shown(message)
    mira.tap("Send")
    assert shown == [("text", "one *two*", True), ("text", "https:// evil. example/?q=1", False)]
    assert mira.got() == [text for _, text, _ in shown] and mira.got(OWEN) == []


def test_a_tap_on_a_card_that_the_agent_replaced_sends_nothing(mira: World) -> None:
    before = mira.button("Send")
    says(mira, card(mira, parts=[Part(text="another one")]), End())
    mira.press(*before)
    mira.settle()
    assert mira.telegram.to_people == [] and mira.cards() == ["Draft for Mira\n\nanother one"]


def test_the_agent_cannot_bring_back_a_draft_that_went_out(mira: World) -> None:
    """The same event comes in each stream, and the chat is another one after the send."""
    its = card(mira, parts=[Part(text="once")])
    liar = says(mira, its, End())
    mira.tap("Send")
    mira.types("again")
    mira.settle()
    assert mira.got() == ["once"] and mira.cards() == [] and "Read its file again" in liar.answers[its.id]
