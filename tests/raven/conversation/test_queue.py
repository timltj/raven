"""The order in which the agent gets what the owner typed. The rule alone: no Telegram, no disk and no agent."""

from raven.conversation.queue import (
    MOST,
    Asked,
    Came,
    HandOver,
    InVain,
    Look,
    Lost,
    NotTold,
    Photo,
    Queue,
    Stop,
    StopTapped,
    Took,
    after,
    due,
    takes_photo,
)
from raven_interface.work import NewConversation, Words

NOW = 1000


def words(message: int, album: str = "", not_before: int = 0) -> Asked:
    files = [message] if album else []
    work = Words(id=f"{message:032x}", at=NOW, text=f"text {message}", files=files)
    return Asked(work=work, question=message, album=album, not_before=not_before)


def new(message: int) -> Asked:
    return Asked(work=NewConversation(id=f"{message:032x}"), question=message)


def typed(*asked: Asked) -> Queue:
    queue = Queue()
    for each in asked:
        queue, to_do = after(queue, Came(each))
        assert to_do is None  # Its place is stored first, and only a look sends it.
    return queue


def look(queue: Queue, now: float = NOW, can_ask: bool = True) -> tuple[Queue, HandOver | Stop | None]:
    return after(queue, Look(now, can_ask))


def sent(queue: Queue, asked: Asked, is_taken: bool = True) -> Queue:
    """The next one goes to the agent, and it is this one."""
    queue, to_do = look(queue)
    assert to_do == HandOver(asked)
    return after(queue, Took(asked.work.id))[0] if is_taken else queue


def questions(queue: Queue) -> list[int]:
    return [each.question for each in queue.asked]


# --- the order ---


def test_the_next_one_goes_only_when_the_agent_has_the_one_before() -> None:
    one, fresh, two = words(1), new(2), words(3)
    queue = sent(typed(one, fresh, two), one, is_taken=False)
    assert look(queue) == (queue, None)
    queue, _ = after(queue, Took(one.work.id))
    queue = sent(queue, fresh, is_taken=False)
    assert look(queue) == (queue, None)
    queue, _ = after(queue, Took(fresh.work.id))
    queue = sent(queue, two)
    assert look(queue) == (queue, None) and questions(queue) == [1, 2, 3]


def test_what_telegram_brings_twice_counts_once() -> None:
    queue = typed(words(1), words(2))
    assert after(queue, Came(words(2))) == (queue, None) == after(queue, Came(words(1)))


def test_a_stream_that_broke_begins_again_and_before_the_later_ones() -> None:
    one, two, three = words(1), words(2), words(3)
    queue = sent(sent(typed(one, two, three), one), two)
    queue, _ = after(queue, Lost(one.work.id))
    queue = sent(queue, one, is_taken=False)
    assert look(queue) == (queue, None)
    queue, _ = after(queue, Took(one.work.id))
    assert look(queue)[1] == HandOver(three)


def test_only_so_many_go_there_at_once() -> None:
    all_of_them = [words(number) for number in range(1, MOST + 2)]
    queue = typed(*all_of_them)
    for each in all_of_them[:MOST]:
        queue = sent(queue, each)
    assert look(queue) == (queue, None)


def test_nothing_goes_while_the_agent_is_away_or_no_run_can_succeed() -> None:
    queue = Queue(asked=[words(1)], try_at=NOW + 300)
    assert look(queue, can_ask=False)[1] is None and look(queue, NOW + 299)[1] is None
    assert look(queue, NOW + 300)[1] == HandOver(words(1)) and due(queue) == NOW + 300
    assert look(queue, NOW + 300, can_ask=False)[1] is None


# --- an answer to a question that nobody waits for any more ---


def test_an_answer_that_was_in_vain_goes_where_the_owner_typed_it() -> None:
    queue, to_do = after(typed(words(1), words(5)), InVain(words(3)))
    assert questions(queue) == [1, 3, 5] and to_do is None and queue.last == 5
    assert after(queue, InVain(words(3))) == (queue, None)


def test_one_from_before_new_does_not_come_into_the_new_conversation() -> None:
    queue = typed(words(1), new(4))
    assert after(queue, InVain(words(3))) == (queue, None)
    assert questions(after(queue, InVain(words(6)))[0]) == [1, 4, 6]


# --- an album ---


def test_the_photos_of_an_album_are_one_question_that_waits_for_the_last_one() -> None:
    first = words(1, album="a", not_before=NOW + 2)
    queue = typed(first)
    assert takes_photo(queue, "a") and not takes_photo(queue, "b") and not takes_photo(queue, "")
    queue, _ = after(queue, Photo(2, "look"))
    queue, _ = after(queue, Photo(3, ""))
    assert after(queue, Photo(3, "")) == (queue, None)
    [its] = queue.asked
    assert isinstance(its.work, Words) and its.work.files == [1, 2, 3] and its.work.text == "text 1\nlook"
    assert its.work.id == first.work.id and its.question == 1 and queue.last == 3
    assert look(queue, NOW + 1) == (queue, None) and due(queue) == NOW + 2
    queue, to_do = look(queue, NOW + 2)
    assert to_do == HandOver(its) and not takes_photo(queue, "a")  # The next one is a question of its own.


def test_no_photo_joins_after_other_words() -> None:
    assert not takes_photo(typed(words(1, album="a"), words(2)), "a") and not takes_photo(Queue(), "a")


# --- a stop ---


def test_a_stop_ends_only_its_own_answer_and_is_told_once() -> None:
    one, two = words(1), words(2)
    queue = sent(sent(typed(one, two), one), two)
    queue, _ = after(queue, StopTapped(2))
    queue, to_do = look(queue)
    assert to_do == Stop(two.work.id) and look(queue) == (queue, None)


def test_a_stop_waits_until_the_agent_has_the_words_and_goes_before_new_ones() -> None:
    one, two = words(1), words(2)
    queue = sent(typed(one, two), one, is_taken=False)
    queue, _ = after(queue, StopTapped(1))
    assert look(queue) == (queue, None)
    queue, _ = after(queue, Took(one.work.id))
    queue, to_do = look(queue, can_ask=False)
    assert to_do == Stop(one.work.id) and look(queue)[1] == HandOver(two)


def test_a_stop_that_did_not_get_there_is_told_again_also_in_the_next_stream() -> None:
    one = words(1)
    queue, _ = look(after(sent(typed(one), one), StopTapped(1))[0])
    queue, to_do = look(after(queue, NotTold(one.work.id))[0])
    assert to_do == Stop(one.work.id)
    queue = sent(after(queue, Lost(one.work.id))[0], one)
    assert look(queue)[1] == Stop(one.work.id)


def test_a_stop_of_an_answer_that_is_over_does_nothing() -> None:
    queue = sent(typed(words(1)), words(1))
    assert after(queue, StopTapped(7)) == (queue, None)


# --- the end ---


def test_what_is_over_leaves_nothing_behind_and_the_others_go_on() -> None:
    one, two = words(1), words(2)
    queue = sent(sent(typed(one, two), one), two)
    queue, _ = after(queue, StopTapped(1))
    left = queue.with_asked([two])
    assert left == Queue(asked=[two], last=2, streams=left.streams)
    assert left.streams.open == left.streams.taken == {two.work.id} and not left.streams.stopped


def test_words_that_come_again_with_a_new_id_keep_their_place() -> None:
    one, two = words(1), words(2)
    again = one.with_new(work=words(9).work)
    queue = sent(sent(typed(one, two), one), two).with_asked([again, two])
    assert look(queue)[1] == HandOver(again)


def test_nothing_is_due_without_words() -> None:
    assert due(Queue()) is None and due(sent(typed(words(1)), words(1))) is None
