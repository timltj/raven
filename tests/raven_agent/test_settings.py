"""The agent gets only its own settings in its environment, and refuses any other one."""

import pytest

from raven_agent.settings import WrongSettings, read_settings

ITS_OWN = {
    "RAVEN_LOGIN": "plan",
    "RAVEN_NAME": "Theo",
    "RAVEN_PRONOUNS": "he/him",
    "RAVEN_TIME_ZONE": "Australia/Perth",
    "RAVEN_SITES": "example.org, *.example.com",
}


def test_it_reads_its_settings_and_leaves_the_rest_of_the_environment() -> None:
    settings = read_settings(ITS_OWN | {"PATH": "/bin"})
    assert (settings.name, settings.time_zone, settings.login) == ("Theo", "Australia/Perth", "plan")
    assert settings.sites == ("example.org", "*.example.com")


@pytest.mark.parametrize(
    "more",
    [
        {"RAVEN_TELEGRAM_TOKEN": "12:PRIVATE"},
        {"RAVEN_CLAUDE_API_KEY": "PRIVATE"},
        {"RAVEN_CLAUDE_TOKEN": "PRIVATE"},
        {"RAVEN_LOGIN": ""},
        {"RAVEN_LOGIN": "PRIVATE"},
    ],
)
def test_it_does_not_start_with_a_token_or_without_the_way_to_pay(more: dict[str, str]) -> None:
    with pytest.raises(WrongSettings) as error:
        read_settings(ITS_OWN | more)
    assert "PRIVATE" not in str(error.value)
