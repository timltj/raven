"""If the times that come in can be right.

The export has the local times of the Mac that made it, and doesn't name the zone. The import takes the one of the
settings. If that is another one, every message would move by the difference, for good. Only the owner can see that, unless
a message would be in the future. So they hear the zone, and how long ago the newest message was.
"""

import time

from raven.core.clock import DAY, HOUR, MINUTE, time_zone
from raven_import.errors import RefusedError

BEHIND = 10 * MINUTE  # The clock of Docker can be, after the Mac slept.

FUTURE = (
    "The newest message in the export is in the future. Look at the clock of this computer, and if RAVEN_TIME_ZONE in "
    ".env is the time zone that the Mac had when it made the export. Then do this step again."
)
USED = "I read the times in the export as {zone}."
IS_IT_RIGHT = (
    "With that, its newest message is {age} old. If that can't be right, the Mac had another time zone when it made the "
    "export. Then put that one into RAVEN_TIME_ZONE in .env, delete the folder import-list/raven-import, and do this step "
    "again. After the import, you can change it back."
)


def zone_used() -> str:
    return USED.format(zone=time_zone().key)


def is_it_right(end: int) -> str:
    """`end` is the time of the newest message."""
    return IS_IT_RIGHT.format(age=_in_words(max(0, int(time.time()) - end)))


def check_times(end: int) -> None:
    if end > time.time() + BEHIND:
        raise RefusedError(FUTURE)


def _in_words(seconds: int) -> str:
    if seconds >= 2 * DAY:
        return f"{seconds // DAY} days"
    return f"{seconds // HOUR} h {seconds % HOUR // MINUTE} min"
