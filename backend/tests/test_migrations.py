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


def test_made_up_trucks_leave_and_real_ones_stay(empty_database):
    def alembic(*arguments: str) -> None:
        environment = os.environ | {"POSTGRES_DB": empty_database.rpartition("/")[2]}
        subprocess.run([sys.executable, "-m", "alembic", *arguments], cwd=ROOT, check=True, env=environment)

    alembic("upgrade", "d1b86f02c9aa")
    made_up, real = "CAB_A1B2C3", "CAB_D4E5F6"  # the second one has an id of the demo, but a key of its own
    with psycopg.connect(empty_database) as connection:
        for dev_id, key in ((made_up, "demo-dev-key-cab-01"), (real, "a real key")):
            connection.execute(
                "INSERT INTO cabs (dev_id, key_hash, key_hint, fleet_name, label, driver_phone, enabled, fw,"
                " tractor, trailer, severity, moving_with_red, max_delta, hottest_wheel, reason, muted,"
                " wheels, total_records) VALUES (%s, encode(sha256(%s), 'hex'), '', '', '', '', true, '',"
                " '', '', 0, false, 0, '', '', false, '[]', 1)",
                (dev_id, key.encode()),
            )
            connection.execute(
                "INSERT INTO cab_hitches (dev_id, tractor, trailer, since) VALUES (%s, 'T', 'P', now())",
                (dev_id,),
            )
    alembic("upgrade", "head")
    with psycopg.connect(empty_database) as connection:
        assert connection.execute("SELECT dev_id, simulated FROM cabs").fetchall() == [(real, False)]
        assert connection.execute("SELECT dev_id FROM cab_hitches").fetchall() == [(real,)]


def test_old_alarm_gets_the_trailer_of_its_record(empty_database):
    def alembic(*arguments: str) -> None:
        environment = os.environ | {"POSTGRES_DB": empty_database.rpartition("/")[2]}
        subprocess.run([sys.executable, "-m", "alembic", *arguments], cwd=ROOT, check=True, env=environment)

    alembic("upgrade", "e6b2c8d41f37")
    with psycopg.connect(empty_database) as connection:
        connection.execute(
            "INSERT INTO cabs (dev_id, key_hint, fleet_name, label, driver_phone, enabled, fw, tractor,"
            " trailer, severity, moving_with_red, max_delta, hottest_wheel, reason, muted, wheels,"
            " total_records) VALUES ('CAB_1', '', '', '', '', true, '', 'TR_001', 'TL_099', 0, false, 0,"
            " '', '', false, '[]', 1)"
        )
        connection.execute(
            "INSERT INTO cab_records (id, dev_id, rec_id, measured_at, received_at, type, tractor, trailer,"
            " unbound, muted, alarm_id, wheel, reason, severity, max_delta, hottest_wheel, wheels, raw)"
            " VALUES (1, 'CAB_1', '1-2', now(), now(), 'alarm', 'TR_001', 'TL_042', false, false, 12,"
            " 'P3-L', 'TEMP_CRITICAL_BRAKE', 3, 0, 'P3-L', '[]', '{}')"
        )
        connection.execute(
            "INSERT INTO cab_alerts (dev_id, record_id, fleet_name, tractor, severity, wheel, label, note,"
            " labeled_by) VALUES ('CAB_1', 1, '', 'TR_001', 3, 'P3-L', 'unreviewed', '', '')"
        )
    alembic("upgrade", "head")
    with psycopg.connect(empty_database) as connection:
        assert connection.execute("SELECT trailer FROM cab_alerts").fetchall() == [("TL_042",)]


def test_question_about_a_file_is_forgotten_by_an_older_bot(empty_database):
    def alembic(*arguments: str) -> None:
        environment = os.environ | {"POSTGRES_DB": empty_database.rpartition("/")[2]}
        subprocess.run([sys.executable, "-m", "alembic", *arguments], cwd=ROOT, check=True, env=environment)

    add = "INSERT INTO drafts (id, status, category, card_resend) VALUES (%s, %s, 'Новини', false)"
    alembic("upgrade", "f2a90c4b7e13")
    with psycopg.connect(empty_database) as connection:
        connection.execute(add, (1, "collecting"))
    alembic("upgrade", "b7d04e9a3c16")
    with psycopg.connect(empty_database) as connection:
        assert connection.execute("SELECT asks_draft_id FROM drafts").fetchall() == [(None,)]
        for number, status, older in ((2, "collecting", 1), (3, "deleted", 1), (4, "deleted", None)):
            connection.execute(add, (number, status))
            connection.execute("UPDATE drafts SET asks_draft_id = %s WHERE id = %s", (older, number))
        connection.execute("UPDATE drafts SET asks_draft_id = 4 WHERE id = 1")
        connection.execute("DELETE FROM drafts WHERE id = 4")
        assert connection.execute("SELECT asks_draft_id FROM drafts WHERE id = 1").fetchone() == (None,)
    alembic("downgrade", "f2a90c4b7e13")
    with psycopg.connect(empty_database) as connection:
        # Its card still shows the question, and the older bot does not know these buttons.
        due = "SELECT id FROM drafts WHERE card_due_at IS NOT NULL"
        assert connection.execute(due).fetchall() == [(2,)]
