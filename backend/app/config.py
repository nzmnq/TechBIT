from functools import lru_cache
from pathlib import Path
from zoneinfo import ZoneInfo

from pydantic import SecretStr
from pydantic_settings import BaseSettings
from sqlalchemy import URL


class Settings(BaseSettings):
    """Read from environment variables with the same names."""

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
    api_url: str = "http://localhost:8000"
    # How the bot itself reaches the site; empty = do not check that the page opened.
    site_check_url: str = ""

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
    return Settings()
