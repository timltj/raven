"""The owner's local time and their night. Both come from the settings: whoever starts the program calls `set_clock`
first."""

from dataclasses import dataclass
from datetime import datetime
from zoneinfo import ZoneInfo

MINUTE, HOUR, DAY = 60, 3600, 24 * 3600


@dataclass(frozen=True)
class Night:
    """The hours without sound. There are none if both are the same."""

    begins: int
    ends: int

    def has(self, hour: int) -> bool:
        if self.begins <= self.ends:
            return self.begins <= hour < self.ends
        return hour >= self.begins or hour < self.ends


_zone: ZoneInfo | None = None
_night = Night(0, 0)


def set_clock(zone: ZoneInfo, night: Night = _night) -> None:
    global _zone, _night
    _zone, _night = zone, night


def time_zone() -> ZoneInfo:
    if _zone is None:  # Python would take the zone of the computer, and nobody would notice.
        raise RuntimeError("set_clock was not called")
    return _zone


def local(at: int) -> datetime:
    return datetime.fromtimestamp(at, time_zone())


def to_seconds(local_time: datetime) -> int:
    """The way back, for a local time that doesn't name its zone."""
    return int(local_time.replace(tzinfo=time_zone()).timestamp())


def length(seconds: int) -> str:
    """How long something lasts, in the largest full unit."""
    for unit, name in ((DAY, "day"), (HOUR, "h"), (MINUTE, "min")):
        if count := seconds // unit:
            return f"{count} {name}{'s' if unit == DAY and count > 1 else ''}"
    return "less than 1 min"


def is_night(at: float) -> bool:
    """Then only an urgent chat, or something that the owner asked for, makes a sound."""
    return _night.has(local(int(at)).hour)


def moment(at: int) -> str:
    """A recent time as the owner sees it."""
    return f"{local(at):%d %b, %H:%M}"


def written(at: int) -> str:
    """A time as Claude sees it."""
    return f"{local(at):%a %d %b %Y, %H:%M}"
