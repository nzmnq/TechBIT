"""Files for Docker that no other test reads, and the settings they pass."""

import pytest
import yaml

from app.config import get_settings
from tests.conftest import ROOT


def services(name: str = "compose.yaml") -> dict[str, dict]:
    return yaml.safe_load((ROOT / name).read_text())["services"]


def test_only_the_bot_knows_the_telegram_token():
    found = services()
    knows = [name for name in found if "TELEGRAM_BOT_TOKEN" in found[name].get("environment", {})]
    assert knows == ["bot"]
    assert found["bot"]["environment"].items() > found["api"]["environment"].items()


@pytest.mark.parametrize("name", ["compose.yaml", "compose.override.yaml"])
def test_only_the_door_and_the_local_database_are_open(name):
    """Api and panel believe the address in X-Forwarded-For, so nobody may get past the door."""
    opened = {key: service["ports"] for key, service in services(name).items() if "ports" in service}
    expected = {"db": ["127.0.0.1:5432:5432"], "door": ["127.0.0.1:${DOOR_PORT:-80}:80"]}
    assert opened == ({} if name == "compose.yaml" else expected)


def test_door_writes_the_address_of_the_client_itself():
    door = (ROOT / "door/Caddyfile").read_text()
    assert "header_up X-Forwarded-For {client_ip}" in door
    assert door.count("reverse_proxy") == 1  # every name goes through the same rule


def test_the_simulator_is_not_on_a_server():
    assert not any("sim" in name for name in services())
    local = services("compose.override.yaml")
    assert local["simulator"]["profiles"] == local["simulator-key"]["profiles"] == ["sim"]


@pytest.mark.parametrize("name", ["panel", "bot"])
def test_settings_of_alarms_and_places_reach_the_containers(name):
    given = services()[name]["environment"]
    assert (given["ALARM_CHAT_ID"], given["PLACE_DAYS"]) == ("${ALARM_CHAT_ID:-}", "${PLACE_DAYS:-365}")


@pytest.fixture
def setting(monkeypatch):
    """Changes a variable and reads the settings again."""
    get_settings.cache_clear()
    yield monkeypatch.setenv
    monkeypatch.undo()
    get_settings.cache_clear()


def test_empty_text_from_compose_means_not_set(setting):
    for name in ("ALARM_CHAT_ID", "PLACE_DAYS"):
        setting(name, "")
    settings = get_settings()
    assert (settings.alarm_chat_id, settings.place_days) == (None, 365)


def test_written_values_are_used(setting):
    for name, value in (("ALARM_CHAT_ID", "-1001234567890"), ("PLACE_DAYS", "0")):
        setting(name, value)
    settings = get_settings()
    assert (settings.alarm_chat_id, settings.place_days) == (-1001234567890, 0)


@pytest.mark.parametrize(
    ("name", "value", "words"),
    [
        ("ALARM_CHAT_ID", "@garage", "потрібен id групи"),
        ("PLACE_DAYS", "-1", "від 0 до 36500"),
        ("PLACE_DAYS", "рік", "від 0 до 36500"),
        ("POSTGRES_PORT", "порт", "valid integer"),
    ],
)
def test_wrong_value_is_named_but_not_shown(setting, name, value, words):
    setting(name, value)
    with pytest.raises(SystemExit) as stop:
        get_settings()
    text = str(stop.value)
    assert f"{name}: " in text and words in text
    assert value not in text
