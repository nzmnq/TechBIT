"""Files for Docker that no other test reads."""

import yaml

from tests.conftest import ROOT


def test_only_the_bot_knows_the_telegram_token():
    services = yaml.safe_load((ROOT / "compose.yaml").read_text())["services"]
    knows = [name for name, service in services.items() if "TELEGRAM_BOT_TOKEN" in service["environment"]]
    assert knows == ["bot"]
    assert services["bot"]["environment"].items() > services["api"]["environment"].items()
