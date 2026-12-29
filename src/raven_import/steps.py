"""The steps of the import, in their order. Each returns what the owner reads: only counts, the time zone that it used, and
how old the newest message is.

Every step can stop at any moment and start again. What is done is in the notes, and isn't done twice.
"""

from collections.abc import Iterable
from pathlib import Path

from pydantic import ValidationError

from raven.chats.attachments import size_in_words
from raven.chats.state import File
from raven.core.app_state import State
from raven.core.redaction import Surnames
from raven.settings import Settings
from raven_agent.sdk import Sdk
from raven_import.attachments import Count, bring, size_of
from raven_import.candidates import Candidates, Person, find_candidates, names
from raven_import.decryption import delete_rest, empty_export, export_id
from raven_import.errors import RefusedError
from raven_import.export import Export, read_export
from raven_import.notes import Chat, Notes, NotesFile, Reading
from raven_import.people_list import delete_list, read_list, write_list
from raven_import.reading import AT_ONCE, Say, read_chats
from raven_import.times import check_times, is_it_right, zone_used
from raven_import.volume import Volume, open_volume

MOST = 2000  # So many of the latest messages of a chat wait for Claude.
FIRST = 2  # So many chats are read before the owner says go.

IS_OVER = "This volume has chats, and the notes of the import are gone. So the import is over."
ASK_OWNER = "The first chats are read. The others come with the step rest, once the owner says so."
FIRST_TWO = "Begin with the step two, so that the owner knows what the rest takes."
NOT_READ = "{count} chats are not read yet. Do the step rest first. Nothing was deleted."
NOT_THERE = "Name the chats with their numbers from the list, or type all. Nothing changed."
NOTHING_THERE = "No chat has come in yet. Do the step fill first. Nothing was deleted."
NO_YES = "Only the word yes counts, once the owner has read the memories. Nothing was deleted."
ANOTHER = (
    "That is another export than the one that came in. Nothing changed. To begin again with this one, delete the volume "
    "raven-data and the folder import-list/raven-import, and make a new list."
)
OTHER_EXPORT = "That is another export than the one that came in. Nothing was deleted."


def make_list(export: Path, password: str, host: Path, settings: Settings) -> str:
    """Check the export, and write who can come in. Nothing else is stored."""
    whole, found = _read(export, password)
    write_list(host, found.people.values())
    size = sum(
        size_of(each.attachments[message.id])
        for each in found.people.values()
        for message in each.messages[-settings.messages_kept :]
        if message.id in each.attachments
    )
    return (
        f"The export is whole. {len(found.people)} people are on the list, and the owner checks it now. "
        f"{found.without_id} others can't come in, because they have no photo, and without it nothing says which account "
        f"is theirs. {_space(size)} {zone_used()} {is_it_right(whole.end)}"
    )


def _space(size: int) -> str:
    return f"Their attachments take {size_in_words(size)}." if size else "They have no attachments."


def _read(export: Path, password: str) -> tuple[Export, Candidates]:
    whole = read_export(export, password)
    check_times(whole.end)
    return whole, find_candidates(whole)


# --- into the volume ---


def fill(export: Path, password: str, host: Path, data: Path, settings: Settings) -> str:
    """Store the chats of the people on the list."""
    whole, found = _read(export, password)
    allowed = read_list(host, found.people)
    data.mkdir(mode=0o700, parents=True, exist_ok=True)
    with open_volume(data, settings) as volume:
        if not volume.notes.exists:
            if volume.chats.all():
                raise RefusedError(IS_OVER)
            volume.notes.write(Notes(export=export_id(export)))
        if export_id(export) != volume.notes.now.export:
            raise RefusedError(ANOTHER)
        first, surnames = names(whole.owner.name)
        # Not whose account it is: that shows only in the pairing, with the code.
        volume.app.change(owners_surnames=Surnames(volume.app.now.secret).marks(surnames, first))
        _leave_out(volume, found.people.keys() - allowed)
        attachments = _store(volume, whole, found, sorted(allowed))
        chats = volume.chats.all()
        count = sum(len(volume.chats.messages(chat)) for chat in chats)
    return f"{len(chats)} chats with {count} messages came in. {attachments} {zone_used()}"


def _leave_out(volume: Volume, out: Iterable[int]) -> None:
    """The owner can also take someone out after a first fill."""
    volume.notes.change(chats={chat: each for chat, each in volume.notes.now.chats.items() if chat not in out})
    for chat in out:
        if volume.chats.exists(chat):
            volume.chats.delete(chat)


def _store(volume: Volume, export: Export, found: Candidates, wanted: list[int]) -> Count:
    """Each chat that isn't there yet. Returns what came in of all of these chats, also at an earlier try."""
    # All at once first, so that no other step takes a half fill for a whole one.
    volume.notes.change(chats={**{chat: Chat(is_stored=False) for chat in wanted}, **volume.notes.now.chats})
    for chat in wanted:
        if not volume.notes.now.chats[chat].is_stored:
            volume.notes.change_chat(chat, attachments=_store_chat(volume, export, found.people[chat]), is_stored=True)
    return sum((volume.notes.now.chats[chat].attachments for chat in wanted), Count())


def _store_chat(volume: Volume, export: Export, person: Person) -> Count:
    """The messages without private details, and the attachments of those that Raven keeps."""
    chats, chat = volume.chats, person.id
    chats.know(chat, person.first_name, person.surnames, None)
    latest = person.messages[-MOST:]
    files, count = dict[int, File](), Count()
    for number in [each.id for each in volume.kept(latest) if each.id in person.attachments]:
        files[number], one = bring(export.sealed, chats, chat, number, person.attachments[number])
        count += one
    clean = [
        each.model_copy(update={"text": chats.redact(chat, each.text), "file": files.get(each.id)}) for each in latest
    ]
    volume.write_history(chat, clean)
    return count


# --- the reading by Claude ---


def read_two(data: Path, me: Path, sdk: Sdk, say: Say, settings: Settings) -> str:
    """Read the two longest chats, and say what the others will take."""
    with open_volume(data, settings) as volume:
        if volume.notes.now.is_told:
            raise RefusedError(ASK_OWNER)
        read_chats(volume, me, sdk, volume.unread()[: FIRST - len(_readings(volume))], say)
        volume.notes.change(is_told=bool(_readings(volume)))
        return f"{_how_far(volume)} {_what_is_left(volume)}"


def read_rest(data: Path, me: Path, sdk: Sdk, say: Say, settings: Settings) -> str:
    """Read all others, after the owner's word."""
    with open_volume(data, settings) as volume:
        if not volume.notes.now.is_told:
            raise RefusedError(FIRST_TWO)
        read_chats(volume, me, sdk, volume.unread(), say)
        return f"{_how_far(volume)} Now the bot can start."


def _readings(volume: Volume) -> list[Reading]:
    chats = volume.notes.now.chats
    return [each.reading for chat, each in chats.items() if each.reading and volume.chats.exists(chat)]


def _how_far(volume: Volume) -> str:
    done, all_of_them = _readings(volume), volume.chats.all()
    silent = sum(not volume.has_memory(chat) for chat in set(all_of_them) - set(volume.unread()))
    failed = [chat for chat, each in volume.notes.now.chats.items() if each.gave_up and volume.chats.exists(chat)]
    count, took = sum(each.messages for each in done), _took(sum(e.seconds for e in done), sum(e.cost for e in done))
    parts = [f"{len(done)} of {len(all_of_them)} chats are read, with {count} messages. The runs took {took}."]
    if silent > 0:
        parts.append(f"In {silent} of them, Claude found nothing to remember.")
    if failed:
        parts.append(f"{len(failed)} chats could not be read. The step rest tries them again with fewer messages.")
    if kept := sum(volume.has_memory(chat) for chat in failed):
        parts.append(f"{kept} of them keep the memory that they had.")
    return " ".join(parts)


def _what_is_left(volume: Volume) -> str:
    left, done = volume.unread(), _readings(volume)
    if not left or not done:
        return ""
    count = sum(len(volume.chats.messages(chat)) for chat in left)
    shortest = min(done, key=lambda each: each.messages)
    # The longest chats came first, so no other one takes more than the shorter one of these.
    most = _took(shortest.seconds * len(left) / AT_ONCE, shortest.cost * len(left))
    return (
        f"{len(left)} chats with {count} messages are left. None is longer than the ones before, so they take at most "
        f"about {most}. They start only with the step rest, after the owner's word."
    )


def _took(seconds: float, cost: float) -> str:
    return f"{max(1, round(seconds / 60))} min and ${cost:.2f} at list price"


def read_again(export: Path, password: str, which: str, data: Path, settings: Settings) -> str:
    """Bring back all messages of some chats, so that Claude reads them once more. Until it has, their memory stays."""
    whole, found = _read(export, password)
    with open_volume(data, settings) as volume:
        if export_id(export) != volume.notes.now.export:
            raise RefusedError(ANOTHER)
        there = {chat for chat in volume.notes.now.chats if volume.chats.exists(chat)}
        numbers = which.split()
        wanted = there if numbers == ["all"] else {int(each) for each in numbers if each.isdecimal()}
        if not wanted or not wanted <= there or (numbers != ["all"] and len(wanted) != len(set(numbers))):
            raise RefusedError(NOT_THERE)
        for chat in wanted:
            volume.notes.change_chat(chat, reading=None, gave_up=False, is_stored=False)
        _store(volume, whole, found, sorted(wanted))
    return f"{len(wanted)} chats wait to be read again. {zone_used()}"


# --- the end ---


def finish(export: Path, answer: str, host: Path, data: Path) -> str:
    """Delete the export and everything that only the import needs. Raven can already run."""
    notes = NotesFile(data)
    if not notes.now.chats:
        raise RefusedError(NOTHING_THERE)
    waiting = sum(not (each.reading or each.gave_up) for each in notes.now.chats.values())
    if waiting and not _has_run(data):  # Once it has, nothing can come in or be read any more.
        raise RefusedError(NOT_READ.format(count=waiting))
    if answer != "yes":
        raise RefusedError(NO_YES)
    if not notes.now.export_is_gone:
        if export_id(export) != notes.now.export:
            raise RefusedError(OTHER_EXPORT)
        empty_export(export)
        notes.change(export_is_gone=True)
    was_there = export.exists()
    is_deleted = delete_rest(export, notes.now.export)
    delete_list(host)
    notes.delete()
    said = "The export, the list and the notes of the import are deleted."
    if not was_there:  # A stop came in the middle, or the folder was typed wrong the second time.
        return f"{said} If you still see its folder, delete that too, because its name can hold the password."
    return said if is_deleted else f"{said} Its folder is still there, and its name can hold the password."


def _has_run(data: Path) -> bool:
    """It may run at this moment, so this only looks, and sets no damaged file aside."""
    try:
        return bool(State.model_validate_json((data / "app.json").read_bytes()).read_at)
    except OSError, ValidationError:
        return False
