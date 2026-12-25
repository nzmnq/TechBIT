from functools import lru_cache
from pathlib import Path
from zoneinfo import ZoneInfo

from pydantic import Field, SecretStr, ValidationError
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy import URL

# What a person has to write in .env, by the name of the setting.
EXPECTED = {
    "alarm_chat_id": "потрібен id групи в Telegram, ціле число, наприклад -1001234567890",
    "place_days": "потрібна кількість днів від 0 до 36500, 0 вимикає стирання",
}


class Settings(BaseSettings):
    """Read from environment variables with the same names."""

    # compose passes a variable that is not set as an empty text
    model_config = SettingsConfigDict(env_ignore_empty=True)

    postgres_host: str = "db"
    postgres_port: int = 5432
    postgres_user: str = "techbit"
    postgres_password: SecretStr = SecretStr("")
    postgres_db: str = "techbit"

    telegram_bot_token: SecretStr = SecretStr("")
    telegram_api_url: str = "https://api.telegram.org"

    media_dir: Path = Path("/data/media")
    # Set only where articles go straight into a local copy of the site.
    site_articles_dir: Path | None = None
    site_media_dir: Path | None = None

    # What people see in links.
    site_url: str = "http://localhost:3000"
    api_url: str = "http://localhost:8000"  # webhooks
    panel_url: str = "http://panel.localhost"  # also for the screens in cabs
    # How the bot itself reaches the site; empty = do not check that the page opened.
    site_check_url: str = ""

    # Telegram group where the bot sends alarms of trucks; empty = they are only shown in the panel.
    alarm_chat_id: int | None = None
    # Places of trucks older than this are erased once a day. 0 keeps them for ever.
    place_days: int = Field(365, ge=0, le=36500)

    timezone: str = "Europe/Kyiv"

    @property
    def tz(self) -> ZoneInfo:
        return ZoneInfo(self.timezone)

    @property
    def database_url(self) -> URL:
        return URL.create(
            "postgresql+psycopg",
            username=self.postgres_user,
            password=self.postgres_password.get_secret_value(),
            host=self.postgres_host,
            port=self.postgres_port,
            database=self.postgres_db,
        )


@lru_cache
def get_settings() -> Settings:
    try:
        return Settings()
    except ValidationError as error:
        # Without the values: the log of a container is no place for a secret.
        wrong = [(str(part["loc"][0]), part["msg"]) for part in error.errors()]
        lines = [f"\n{name.upper()}: {EXPECTED.get(name, message)}" for name, message in wrong]
        raise SystemExit("Помилка в налаштуваннях, перевірте backend/.env" + "".join(lines)) from None
