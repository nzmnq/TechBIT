import os
import subprocess
import sys

import psycopg
import pytest
from psycopg import sql

from app.config import get_settings
from tests.conftest import ROOT

INITIAL = "5d88249e573d"


@pytest.fixture
def empty_database():
    """A second database, only for the steps of the migrations."""
    name = f"{os.environ['POSTGRES_DB']}_steps"
    assert "test" in name
    server = get_settings().database_url.set(drivername="postgresql", database="postgres")
    drop = sql.SQL("DROP DATABASE IF EXISTS {} WITH (FORCE)").format(sql.Identifier(name))
    with psycopg.connect(server.render_as_string(hide_password=False), autocommit=True) as connection:
        connection.execute(drop)
        connection.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(name)))
        yield server.set(database=name).render_as_string(hide_password=False)
        connection.execute(drop)


def test_data_survives_every_step(empty_database):
    def alembic(*arguments: str) -> None:
        environment = os.environ | {"POSTGRES_DB": empty_database.rpartition("/")[2]}
        subprocess.run([sys.executable, "-m", "alembic", *arguments], cwd=ROOT, check=True, env=environment)

    def attempts() -> list[tuple]:
        with psycopg.connect(empty_database) as connection:
            return connection.execute("SELECT text, media_attempts FROM draft_blocks").fetchall()

    alembic("upgrade", INITIAL)
    with psycopg.connect(empty_database) as connection:
        connection.execute(
            "INSERT INTO drafts (id, status, category, card_resend) VALUES (1, 'collecting', 'Новини', false)"
        )
        connection.execute(
            "INSERT INTO draft_blocks (draft_id, position, kind, text, continues, media_state)"
            " VALUES (1, 10, 'photo', 'Підпис', false, 'pending')"
        )
    alembic("upgrade", "head")
    assert attempts() == [("Підпис", 0)]
    alembic("check")  # the models and the migrations describe the same tables
    alembic("downgrade", INITIAL)
    with pytest.raises(psycopg.errors.UndefinedColumn):
        attempts()
    alembic("upgrade", "head")
    assert attempts() == [("Підпис", 0)]
