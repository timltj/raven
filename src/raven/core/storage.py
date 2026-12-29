"""Files that are written whole. There is no database, so each file is the only truth about what is in it."""

import os
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Self

from pydantic import BaseModel, ConfigDict, ValidationError


class Record(BaseModel):
    """What a file or a line of one holds: a few fields. It never changes in memory: make a copy, and write that one."""

    model_config = ConfigDict(frozen=True, extra="ignore")

    def with_new(self, **values: object) -> Self:
        """A copy with other values. `model_copy` alone also takes a name that is no field, and nothing would ever read
        it."""
        if unknown := values.keys() - type(self).model_fields.keys():
            raise TypeError(f"{type(self).__name__} has no field {', '.join(sorted(unknown))}")
        return self.model_copy(update=values)


class DamagedError(Exception):
    """A file can't be read. It has another name now, so that a new one can start, except after `only_look`."""


def write_whole(path: Path, content: str | bytes) -> None:
    """Write a whole file in one step, or change nothing. Only the owner's account can open it and its new folders."""
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    new = path.with_name(f".{path.name}.new")
    # Always a new file. One that is there is from a stop in the middle, or a link that a run planted in its folder.
    new.unlink(missing_ok=True)
    with os.fdopen(os.open(new, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "wb") as file:
        file.write(content.encode() if isinstance(content, str) else content)
        file.flush()
        os.fsync(file.fileno())
    new.replace(path)
    # The new name must be on the disk too. Else a power cut brings the old file back, and a sent message could go
    # again.
    sync(path.parent)


def sync(path: Path) -> None:
    """Return only when this file, or the names in this folder, will survive a power cut."""
    there = os.open(path, os.O_RDONLY)
    try:
        os.fsync(there)
    finally:
        os.close(there)


def read_whole[T: Record](path: Path, kind: type[T], only_look: bool = False) -> T | None:
    """None if there is no file yet. With `only_look`, also a damaged file stays as it is."""
    try:
        return kind.model_validate_json(path.read_bytes())
    except FileNotFoundError:
        return None
    except ValidationError:
        if not only_look:
            set_aside(path)
        raise DamagedError from None  # The text of the error quotes the file.


class StateFile[T: Record]:
    """Read a field with `file.now.owner`, and change it with `file.change(owner=...)`, which writes the file first."""

    def __init__(self, path: Path, empty: T) -> None:
        """`empty` counts until something is written, and in place of a damaged file."""
        self._path = path
        self.was_damaged = False
        try:
            found = read_whole(path, type(empty))
        except DamagedError:
            found, self.was_damaged = None, True
        self.now = found or empty

    def change(self, **values: object) -> None:
        new = self.now.with_new(**values)
        write_whole(self._path, new.model_dump_json())
        self.now = new


def read_lines[T: Record](path: Path, kind: type[T], only_look: bool = False) -> list[T]:
    """A file with one object on each line. Empty if there is no file yet. `only_look` is as in `read_whole`."""
    try:
        return [kind.model_validate_json(line) for line in path.read_bytes().splitlines()]
    except FileNotFoundError:
        return []
    except ValidationError:
        if not only_look:
            set_aside(path)
        raise DamagedError from None


def write_lines(path: Path, lines: Sequence[Record]) -> None:
    write_whole(path, "".join(f"{line.model_dump_json(exclude_defaults=True)}\n" for line in lines))


class FileCache[T]:
    """What was last read of each file, for as long as the file is the same. It asks the disk each time, so a file that
    was changed, damaged or deleted is read again at once. What it gives is shared, so nobody may change it."""

    def __init__(self, read: Callable[[Path], T]) -> None:
        self._read = read
        self._kept: dict[Path, tuple[tuple[int, ...] | None, T]] = {}

    def get(self, path: Path) -> T:
        stamp = _stamp(path)  # Before the file is read: if it changes in between, the next call reads it again.
        if (kept := self._kept.get(path)) and kept[0] == stamp:
            return kept[1]
        self.forget(path)  # Reading can fail.
        found = self._read(path)
        self._kept[path] = stamp, found
        return found

    def forget(self, path: Path) -> None:
        """Call it before a write too: a new file can get the inode of an old one, within one tick of the clock."""
        self._kept.pop(path, None)


def _stamp(path: Path) -> tuple[int, ...] | None:
    """Tells if a file is still the same. None if there is none."""
    try:
        now = os.stat(path)
    except FileNotFoundError:
        return None
    return now.st_ino, now.st_size, now.st_mtime_ns, now.st_ctime_ns


def set_aside(path: Path) -> None:
    path.replace(path.with_name(f"{path.name}.damaged"))
