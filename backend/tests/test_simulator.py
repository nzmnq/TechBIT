"""The made-up truck of tools/device_sim: real way of the records, but never in Telegram or in training."""

from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import func, select

from app import cli
from app.fleet import service
from app.fleet.models import Cab, CabAlert, CabHitch, CabRecord
from app.fleet.service import FleetError
from tests.fleet_tools import CAB, alarm, record, start

SIM, KEY = "CAB_C30001", "a-key-of-the-simulator"
RESET = "/api/simulator/reset"


@pytest.fixture
async def simulator(fleet):
    await register(fleet)
    return fleet


async def register(fleet, key: str = KEY) -> None:
    async with fleet.sessions() as session:
        await service.add_simulator(session, SIM, key)
        await session.commit()
    fleet.keys[SIM] = key


async def reset(fleet, dev_id: str = SIM, key: str | None = None):
    headers = {"X-Device-Id": dev_id, "X-Device-Key": fleet.keys[dev_id] if key is None else key}
    return await fleet.stranger.post(RESET, headers=headers)


async def rows(fleet, table, dev_id: str) -> int:
    async with fleet.sessions() as session:
        return await session.scalar(select(func.count()).select_from(table).where(table.dev_id == dev_id))


async def test_alarm_is_in_the_panel_but_not_in_telegram(simulator):
    simulator.settings.alarm_chat_id = -100
    await simulator.send(alarm("1-2"), dev_id=SIM)
    await simulator.send(alarm("1-2"))
    truck = await simulator.truck(SIM)
    assert (truck["severity"], truck["simulated"], truck["label"]) == (3, True, "Симулятор")
    assert (await simulator.truck())["simulated"] is False
    assert {a["dev_id"]: a["simulated"] for a in await simulator.alerts()} == {SIM: True, CAB: False}
    async with simulator.sessions() as session:
        found = await session.execute(select(CabAlert.dev_id, CabAlert.message))
        messages = {dev_id: message for dev_id, message in found}
    assert messages == {SIM: None, CAB: "queued"}


async def test_answers_about_it_do_not_train_a_model(simulator):
    for dev_id in (SIM, CAB):
        await simulator.send(alarm("1-2"), dev_id=dev_id)
    for item in await simulator.alerts():
        body = {"label": "brake_caliper"}
        response = await simulator.client.post(f"/api/alerts/{item['id']}/label", json=body)
        assert response.status_code == 200, response.text
    assert (await simulator.get("/api/fleet"))["labeled_alerts"] == 1
    for labeled in (0, 1):
        path = f"/api/export/ml?format=jsonl&labeled_only={labeled}"
        lines = (await simulator.client.get(path)).text.splitlines()
        assert len(lines) == 1 and CAB in lines[0]


async def test_new_trip_erases_only_the_old_one(simulator):
    now = datetime.now(UTC)
    for dev_id in (SIM, CAB):
        await simulator.send(record("1-2", ts=now), alarm("1-3", ts=now), dev_id=dev_id)
    answer = await reset(simulator)
    assert (answer.status_code, answer.json()) == (200, {"ok": True, "erased": 2})
    for table in (CabRecord, CabAlert, CabHitch):
        assert (await rows(simulator, table, SIM), await rows(simulator, table, CAB) > 0) == (0, True), table
    assert [v["dev_id"] for v in (await simulator.get("/api/fleet"))["vehicles"]] == [CAB]

    # The next trip counts its records from the start again and begins earlier than the last one ended.
    await simulator.send(record("1-2", ts=now - timedelta(hours=2), kmh=11), dev_id=SIM)
    truck = await simulator.truck(SIM)
    assert (truck["severity"], truck["kmh"], truck["total_records"]) == (0, 11, 1)


async def test_new_trip_waits_for_its_first_data(simulator):
    await simulator.send(alarm("2-9"), dev_id=SIM)
    assert (await reset(simulator)).status_code == 200
    await simulator.send(start("2-1"), dev_id=SIM)
    truck = await simulator.truck(SIM)
    assert (truck["waiting"], truck["status_code"], truck["kmh"]) == (True, "ok", None)
    assert (truck["tractor"], truck["trailer"], await rows(simulator, CabHitch, SIM)) == (SIM, "", 0)

    await simulator.send(record("2-2", tractor="TR_01", trailer="TL_001"), dev_id=SIM)
    truck = await simulator.truck(SIM)
    assert (truck["waiting"], truck["tractor"], truck["trailer"]) == (False, "TR_01", "TL_001")
    assert await rows(simulator, CabHitch, SIM) == 1


async def test_record_without_a_time_gets_the_time_of_the_road(simulator):
    """Right after power on the cab does not know the time, and the trip is two hours behind the clock."""
    now = datetime.now(UTC).replace(microsecond=0)
    road, future = now - timedelta(hours=2), now + timedelta(hours=2)
    for dev_id, number, clock, expected in (
        (SIM, 2, road, road),
        (SIM, 3, future, now),
        (SIM, 4, None, now),
        (CAB, 2, road, now),  # a real cab cannot move its records
    ):
        body = {
            "v": 1,
            "dev": dev_id,
            "fw": "3.0.0",
            "recs": [record(f"1-{number}", ts="1970-01-01T00:00:00Z")],
        }
        headers = {"X-Device-Key": simulator.keys[dev_id]}
        headers["X-Simulator-Time"] = str(int(clock.timestamp())) if clock else "soon"
        response = await simulator.stranger.post("/api/ingest", json=body, headers=headers)
        assert response.json()["ack"] == [f"1-{number}"]
        async with simulator.sessions() as session:
            newest = select(CabRecord.measured_at).where(CabRecord.dev_id == dev_id)
            found = await session.scalar(newest.order_by(CabRecord.id.desc()).limit(1))
        assert abs(found - expected) < timedelta(seconds=30), (dev_id, number)


async def test_records_of_a_real_cab_cannot_be_erased(simulator):
    await simulator.send(record())
    for dev_id, key, status in (
        (CAB, None, 403),
        (SIM, "wrong", 401),
        (SIM, "", 401),
        ("CAB_NOBODY", KEY, 401),
    ):
        assert (await reset(simulator, dev_id, key)).status_code == status, dev_id
    assert await rows(simulator, CabRecord, CAB) == 1


async def test_real_cab_does_not_become_a_simulator(fleet):
    async with fleet.sessions() as session:
        with pytest.raises(FleetError, match="not_a_simulator"):
            await service.add_simulator(session, CAB, KEY)
    await fleet.send(record())  # its key is the same


async def test_every_start_gives_a_new_key(simulator):
    await register(simulator, "the second key")
    assert (await reset(simulator, key=KEY)).status_code == 401
    assert (await reset(simulator)).status_code == 200


async def test_it_comes_back_after_a_person_deleted_it(simulator):
    assert (await simulator.client.delete(f"/api/devices/{SIM}")).status_code == 200
    await register(simulator, "the second key")
    await simulator.send(record(), dev_id=SIM)
    assert (await simulator.truck(SIM))["simulated"] is True

    # Added by hand, the same id is an ordinary screen.
    await simulator.client.delete(f"/api/devices/{SIM}")
    await simulator.client.post("/api/devices", json={"dev_id": SIM})
    async with simulator.sessions() as session:
        assert (await session.get(Cab, SIM)).simulated is False


async def test_command_writes_the_key_that_works(simulator, tmp_path, capsys):
    file = tmp_path / "key"
    await cli.run(cli.parse(["simulator", str(file)]))
    key = file.read_text()
    assert len(key) == 32 and key not in capsys.readouterr().out
    assert (await reset(simulator, key=key)).status_code == 200
