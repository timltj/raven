"""The export has local times and no zone. The one of the settings counts, and the owner sees if that can be right."""

from datetime import datetime, timedelta

from tests.raven.harness import MIRA
from tests.raven_import.fake_export import LOCAL, Move


def in_the_zone_of(move: Move, hours: int) -> None:
    """The Mac was so many hours behind Perth when it wrote the export."""
    for chat in move.export.chats.values():
        for said in chat.said:
            said.when = f"{datetime.fromisoformat(said.when) - timedelta(hours=hours):%Y-%m-%d %H:%M}"


def test_the_zone_of_the_settings_is_that_of_the_export(move: Move) -> None:
    move.settings["TIME_ZONE"] = "Europe/Berlin"
    in_the_zone_of(move, 7)
    move.fill()
    at = int(datetime(2026, 12, 20, 10, tzinfo=LOCAL).timestamp())
    assert f'"at":{at},"by":"person","text":"hey PRIVATE-A"' in move.stored()


def test_the_owner_sees_the_zone_and_the_age_of_the_newest_message_before_anything_is_stored(move: Move) -> None:
    """Nothing in the export shows that the Mac was in another zone. The age does, if they know when they made it."""
    in_the_zone_of(move, 7)
    move.save()
    said = move.run("list")  # It is noon of the 26th, and the newest message is from 9:00 of the day before.
    assert "Australia/Perth" in said and "is 34 h 0 min old" in said and "RAVEN_TIME_ZONE" in said
    assert not move.data.exists()
    move.owner_checks()
    assert "Australia/Perth" in move.run("fill")


def test_a_newest_message_in_the_future_is_refused(move: Move) -> None:
    """Telegram refuses a reply after 24 hours, and Send would stay for longer."""
    move.export.says(MIRA, MIRA, 111, "2026-12-26 13:00", "LATE")
    move.save()
    assert "in the future" in move.run("list") and not move.people.exists()
    move.now += 3600
    assert "REFUSED" not in move.run("list")
    move.owner_checks()
    move.now -= 3600
    assert "in the future" in move.run("fill") and not move.data.exists()
