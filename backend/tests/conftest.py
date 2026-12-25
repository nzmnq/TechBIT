import os
import subprocess
import sys
from pathlib import Path

import psycopg
import pytest
from psycopg import sql
from sqlalchemy import text

from app.config import Settings, get_settings
from app.db import make_sessions
from app.models import Base
from tests.fleet_tools import run_fleet

ROOT = Path(__file__).parent.parent


@pytest.fixture(scope="session")
def database() -> None:
    """A fresh database built by the real migrations. Its name must contain "test"."""
    name = os.environ["POSTGRES_DB"]
    assert "test" in name, "refusing to drop a database that is not for tests"
    url = get_settings().database_url.set(drivername="postgresql", database="postgres")
    with psycopg.connect(url.render_as_string(hide_password=False), autocommit=True) as connection:
        connection.execute(sql.SQL("DROP DATABASE IF EXISTS {} WITH (FORCE)").format(sql.Identifier(name)))
        connection.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(name)))
    subprocess.run([sys.executable, "-m", "alembic", "upgrade", "head"], cwd=ROOT, check=True)


@pytest.fixture(scope="session")
def session_factory(database):
    return make_sessions()


@pytest.fixture
async def sessions(session_factory):
    """Session factory over empty tables."""
    yield session_factory
    tables = ", ".join(table.name for table in Base.metadata.sorted_tables)
    async with session_factory() as session:
        await session.execute(text(f"TRUNCATE {tables} RESTART IDENTITY CASCADE"))
        await session.commit()


@pytest.fixture
def settings(tmp_path) -> Settings:
    """Settings with every folder inside a temporary directory."""
    folders = {name: tmp_path / name for name in ("media", "site_articles", "site_media")}
    for folder in folders.values():
        folder.mkdir()
    return Settings(
        media_dir=folders["media"],
        site_articles_dir=folders["site_articles"],
        site_media_dir=folders["site_media"],
        site_check_url="",
    )


@pytest.fixture
async def fleet(sessions, settings):
    """The dispatcher panel with one cab, see tests/fleet_tools.py."""
    settings.place_days = 0  # the cleaning at the start would run against the test
    async with run_fleet(sessions, settings) as fleet:
        await fleet.add()
        yield fleet
