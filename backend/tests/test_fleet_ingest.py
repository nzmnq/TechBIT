"""What the server keeps of the records from cabs: history, alarms and the live state of a truck."""

import asyncio
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import select

from app.fleet.models import CabRecord
from tests.fleet_tools import CAB, alarm, record


def at(clock: str) -> str:
    return f"2026-12-20T{clock}:00Z"


def cab_body(rec_id: str, *, trailer: bytes = b"TL_042", wheel: bytes = b"P3-L", kmh: int = 80) -> bytes:
    """One alarm byte for byte as firmware/lib/TechBitCabLogic/QueueCodec.cpp prints it."""
    return (
        b'{"v":1,"dev":"CAB_A1B2C3","fw":"3.0.0","recs":[{"id":"%b","t":"2026-12-20T12:00:00Z","type":"alarm",'
        b'"lat":49.84120,"lon":23.81240,"kmh":%d,"vbus":5.04,"tractor":"TR_001","trailer":"%b",'
        b'"unbound":false,"alarmId":12,"wheel":"%b","reason":"TEMP_CRITICAL_BRAKE","wheels":['
        b'{"w":"P3-L","c":102.4,"vib":2,"sev":3},{"w":"P3-R","c":45.0,"vib":0,"sev":0}]}]}'
    ) % (rec_id.encode(), kmh, trailer, wheel)


async def history(fleet) -> list[str]:
    return [item["rec_id"] for item in (await fleet.get(f"/api/vehicles/{CAB}"))["history"]]


# Repeats


async def test_repeated_record_is_confirmed_but_not_stored_again(fleet):
    for _ in range(2):
        assert await fleet.send(alarm("17-500")) == {"ack": ["17-500"], "cfg": 1, "fw": None}
    assert len(await fleet.alerts()) == 1
    assert len((await fleet.get("/api/fleet"))["telegram_recent"]) == 1
    assert await history(fleet) == ["17-500"]
    assert (await fleet.truck())["total_records"] == 1


async def test_same_id_twice_in_one_batch_is_one_record(fleet):
    reply = await fleet.send(alarm("5-7"), alarm("5-7"), record("5-8", ts=at("12:01")))
    assert set(reply["ack"]) == {"5-7", "5-8"}
    assert await history(fleet) == ["5-7", "5-8"]
    assert [item["rec_id"] for item in await fleet.alerts()] == ["5-7"]


async def test_same_records_posted_at_the_same_time_are_stored_once(fleet):
    records = [alarm(f"6-{i}", ts=at(f"12:0{i}")) for i in range(2, 7)]
    # The opposite order would lock two transactions against each other if batches did not wait in turn.
    batches = [records, records[::-1]] * 3
    replies = await asyncio.gather(*(fleet.send(*batch) for batch in batches))
    assert [reply["ack"] for reply in replies] == [[item["id"] for item in batch] for batch in batches]
    assert await history(fleet) == ["6-2", "6-3", "6-4", "6-5", "6-6"]
    assert len(await fleet.alerts()) == 5
    assert (await fleet.truck())["total_records"] == 5


async def test_batches_of_one_cab_at_the_same_time_see_each_other(fleet):
    yellow = [record(f"8-{i}", ts=at(f"12:1{i}"), sev=2, hot_temp=75.0) for i in range(2, 8)]
    await asyncio.gather(*(fleet.send(item) for item in yellow))
    assert (await fleet.truck())["total_records"] == 6
    assert len(await fleet.alerts()) == 1  # only the first one made the state worse


async def test_bad_optional_fields_do_not_block_the_queue(fleet):
    # The cab sends one alarm at a time and repeats it until its id is in the ack.
    queue = {
        "7-1": cab_body("7-1", kmh=259),
        "7-2": cab_body("7-2", wheel=b'P3"L'),
        "7-3": cab_body("7-3", trailer=b"\xff\x01"),
        "7-4": cab_body("7-4"),
    }
    for rec_id, body in queue.items():
        response = await fleet.post(body)
        assert (response.status_code, response.json().get("ack")) == (200, [rec_id]), response.text
    alerts = {item["rec_id"]: item for item in await fleet.alerts()}
    assert alerts.keys() == queue.keys()
    assert {item["severity"] for item in alerts.values()} == {3}
    assert alerts["7-1"]["kmh"] is None
    assert alerts["7-2"]["wheel"] == "P3-L"  # the hottest one instead of the unreadable code
    assert alerts["7-3"]["trailer"] == "?"


# Which records become alarms


async def test_state_that_repeats_a_warning_is_not_a_new_alarm(fleet):
    warning = {"reason": "TEMP_DELTA_HIGH", "sev": 2, "hot_temp": 74.0}
    await fleet.send(record("17-600", rec_type="alarm", wheel="P3-L", **warning))
    await fleet.send(record("17-601", ts=at("12:01"), **warning))
    assert [item["rec_id"] for item in await fleet.alerts()] == ["17-600"]
    await fleet.send(record("17-602", ts=at("12:02"), reason="TEMP_CRITICAL_BRAKE", sev=3, hot_temp=118.0))
    assert [item["rec_id"] for item in await fleet.alerts()] == ["17-602", "17-600"]


async def test_late_alarm_is_reported_but_does_not_change_the_live_state(fleet):
    await fleet.send(record("3-9", ts=at("14:00")))
    await fleet.send(alarm("3-4", ts=at("13:00")))
    truck = await fleet.truck()
    assert (truck["severity"], truck["max_temp_c"], truck["last_rec_utc"]) == (0, 44.5, at("14:00"))
    [item] = await fleet.alerts()
    assert (item["rec_id"], item["severity"], item["ts_utc"]) == ("3-4", 3, at("13:00"))


async def test_warning_that_is_over_comes_from_the_queue_as_one_alarm(fleet):
    # Without signal the states pile up, then the cab sends them newest first, five in a batch.
    await fleet.send(record("4-20", ts=at("12:20")))
    yellow = [record(f"4-{i}", ts=at(f"12:{i}"), sev=2, hot_temp=75.0) for i in range(19, 9, -1)]
    await fleet.send(*yellow[:5])
    await fleet.send(*yellow[5:])
    assert [item["rec_id"] for item in await fleet.alerts()] == ["4-19"]
    assert (await fleet.truck())["severity"] == 0


# Live state


async def test_alarm_of_a_foreign_trailer_does_not_change_the_own_truck(fleet):
    await fleet.send(record("17-10", hot_temp=42.0))
    await fleet.send(alarm("17-11", ts=at("12:01"), trailer="TL_999", unbound=True))
    truck = await fleet.truck()
    assert (truck["trailer"], truck["severity"], truck["max_temp_c"]) == ("TL_042", 0, 43.0)
    [item] = await fleet.alerts()
    assert (item["unbound"], item["trailer"]) == (True, "TL_999")
    # The cab puts the temperatures of its own wheels into such a record.
    assert (item["wheel_c"], item["pair_c"]) == (None, None)


async def test_muted_truck_is_marked_until_it_can_warn_again(fleet):
    async def muted() -> bool:
        in_list = (await fleet.truck())["muted"]
        assert (await fleet.get(f"/api/vehicles/{CAB}"))["vehicle"]["muted"] is in_list
        return in_list

    await fleet.send(record("1-2", ts=at("12:00")))
    assert not await muted()
    await fleet.send(record("1-3", ts=at("12:10"), muted=True))
    assert await muted()

    # Neither an old record from the queue, nor a restart, nor another truck's trailer clears the mark.
    await fleet.send(record("0-4", ts=at("12:05")))
    await fleet.send(record("1-5", ts=at("12:11"), rec_type="boot"))
    await fleet.send(record("1-6", ts=at("12:12"), unbound=True))
    assert await muted()

    await fleet.send(alarm("1-7", ts=at("12:13"), muted=True))
    assert (await fleet.alerts())[0]["muted"]
    assert "Тривоги вимкнено" in (await fleet.get("/api/fleet"))["telegram_recent"][0]["text"]

    await fleet.send(record("1-8", ts=at("12:14")))
    assert not await muted()
    async with fleet.sessions() as session:
        marked = await session.scalars(select(CabRecord.rec_id).where(CabRecord.muted).order_by(CabRecord.id))
        assert list(marked) == ["1-3", "1-7"]


async def test_history_of_trailers(fleet):
    async def hitches() -> list[tuple]:
        found = (await fleet.get(f"/api/vehicles/{CAB}"))["hitch_history"]
        return [(item["trailer"], item["from_utc"], item["to_utc"]) for item in found]

    await fleet.send(
        record("1-2", ts=at("12:00")),
        record("1-3", ts=at("12:01")),
        record("1-4", ts=at("12:30"), rec_type="trailer_changed", trailer="TL_099"),
    )
    first = ("TL_042", at("12:00"), at("12:30"))
    assert await hitches() == [("TL_099", at("12:30"), None), first]
    await fleet.send(record("0-5", ts=at("12:15")))  # late, with the trailer that is already gone
    assert (await fleet.truck())["trailer"] == "TL_099"
    await fleet.send(record("1-6", ts=at("13:00"), trailer=""))
    assert await hitches() == [("TL_099", at("12:30"), at("13:00")), first]


async def test_silent_sensors_do_not_keep_old_temperatures(fleet):
    async def after(rec_id: str, clock: str, wheels: int, **fields) -> dict:
        sent = record(rec_id, ts=at(clock), **fields)
        await fleet.send(sent | {"wheels": sent["wheels"][:wheels]})
        return await fleet.truck()

    truck = await after("q-2", "12:00", 4)
    assert (len(truck["wheels"]), truck["max_temp_c"]) == (4, 44.5)
    # The cab has restarted and has not heard the sensors yet, so the last known picture stays.
    truck = await after("q-3", "12:01", 0, rec_type="boot")
    assert (len(truck["wheels"]), truck["max_temp_c"]) == (4, 44.5)
    # The module of the trailer is silent: only the wheels of the tractor are left.
    truck = await after("q-4", "12:02", 2)
    assert [wheel["w"] for wheel in truck["wheels"]] == ["T1-L", "T1-R"]
    # Both modules are silent: no number may look current.
    truck = await after("q-5", "12:03", 0)
    shown = (truck["wheels"], truck["max_temp_c"], truck["max_delta_c"], truck["hottest_wheel"])
    assert shown == ([], None, 0.0, "")


async def test_red_alarm_stays_while_its_module_is_silent(fleet):
    await fleet.send(alarm("r-2", ts=at("12:00")))
    # The screen in the cab keeps the alarm (alarmId stays), although the trailer sends nothing any more.
    quiet = alarm("r-3", ts=at("12:01"), rec_type="state")
    await fleet.send(quiet | {"wheels": quiet["wheels"][:2]})
    truck = await fleet.truck()
    assert (truck["severity"], truck["hottest_wheel"], len(truck["wheels"])) == (3, "P3-L", 2)
    # The driver has confirmed it, so the alarm is over.
    calm = record("r-4", ts=at("12:02"))
    await fleet.send(calm | {"wheels": calm["wheels"][:2]})
    assert (await fleet.truck())["severity"] == 0


async def test_restart_of_the_cab_keeps_the_last_known_state(fleet):
    # The firmware never sends "boot": it counts from 1 again and has not heard any wheel yet.
    await fleet.send(alarm("16-9", ts=at("12:00")))
    await fleet.send(record("17-1", ts=at("12:01")) | {"wheels": []})
    truck = await fleet.truck()
    assert (truck["severity"], truck["reason"], truck["max_temp_c"]) == (3, "TEMP_CRITICAL_BRAKE", 118.0)
    assert len(truck["wheels"]) == 4


async def test_unknown_speed_does_not_leave_the_old_one(fleet):
    for rec_id, sent, shown in (("k-2", 54, 54), ("k-3", -1, None)):
        await fleet.send(record(rec_id, kmh=sent))
        assert (await fleet.truck())["kmh"] == shown


async def test_late_record_does_not_replace_a_live_red_alarm(fleet):
    await fleet.send(alarm("b-3", ts=at("14:00"), hot_temp=112.0))
    await fleet.send(record("b-2", ts=at("13:00"), hot_temp=41.0))
    truck = await fleet.truck()
    assert (truck["severity"], truck["max_temp_c"], truck["last_rec_utc"]) == (3, 112.0, at("14:00"))
    assert await history(fleet) == ["b-2", "b-3"]


async def test_record_without_a_time_does_not_replace_a_newer_one(fleet):
    """Without a clock the cab sends the year 1970. Its queue goes out newest first."""
    unknown = "1970-01-01T00:00:00Z"
    await fleet.send(alarm("5-10", ts=unknown))
    await fleet.send(record("5-9", ts=unknown), record("4-200", ts=unknown))
    assert (await fleet.truck())["severity"] == 3
    await fleet.send(record("5-11", ts=unknown))
    assert (await fleet.truck())["severity"] == 0
    await fleet.send(alarm("6-2", ts=unknown))  # the cab has started again and counts from the beginning
    assert (await fleet.truck())["severity"] == 3


# The clock of a cab can be missing or wrong. The numbers of its records are always in order.

NO_CLOCK = "1970-01-01T00:00:00Z"
YELLOW = {"reason": "TEMP_DELTA_HIGH", "sev": 2, "hot_temp": 75.0}


def ago(**time) -> datetime:
    return datetime.now(UTC) - timedelta(**time)


def only(unit: str, item: dict) -> dict:
    """The module of the other unit is silent."""
    return item | {"wheels": [wheel for wheel in item["wheels"] if wheel["w"][0] == unit]}


async def test_red_replaces_a_green_record_without_a_time(fleet):
    await fleet.send(record("5-10", rec_type="trailer_changed", ts=NO_CLOCK))
    await fleet.send(alarm("5-20", ts=ago(minutes=30)))
    assert (await fleet.truck())["severity"] == 3
    # The module goes silent, but the cab still shows the alarm.
    await fleet.send(only("T", alarm("5-25", ts=ago(minutes=28), rec_type="module_lost")) | {"wheel": "P0"})
    await fleet.send(only("T", alarm("5-26", ts=ago(minutes=27), rec_type="state")))
    assert (await fleet.truck())["severity"] == 3


@pytest.mark.parametrize(
    ("green", "red"),
    [
        (ago(minutes=5), ago(minutes=5)),
        (ago(seconds=10), ago(minutes=3)),
        (ago(minutes=-4), NO_CLOCK),
    ],
    ids=["same second", "clock went back", "clock was ahead"],
)
async def test_red_with_the_next_number_wins_whatever_its_time_is(fleet, green, red):
    await fleet.send(record("5-10", ts=green))
    await fleet.send(alarm("5-11", ts=red))
    assert (await fleet.truck())["severity"] == 3


async def test_yellow_of_one_module_does_not_end_the_red_of_a_silent_one(fleet):
    await fleet.send(alarm("5-10", ts=ago(minutes=9)))
    yellow = only("T", alarm("5-11", ts=ago(minutes=5), wheel="T1-L", reason="TEMP_DELTA_HIGH", alarmId=3))
    yellow["wheels"][0] |= {"c": 80.0, "sev": 2}
    await fleet.send(yellow)
    await fleet.send(only("T", alarm("5-12", ts=ago(minutes=4), rec_type="state")))
    assert (await fleet.truck())["severity"] == 3


async def test_broken_sensor_on_a_weak_radio_is_one_alarm(fleet):
    for i in range(6):
        item = record(f"5-{i + 2}", ts=ago(minutes=9 - i))
        item["wheels"][2] |= {"c": 0.0, "sev": 1 if i % 2 else 2, "open": True}
        await fleet.send(item)
    assert len(await fleet.alerts()) == 1


async def test_cab_with_erased_memory_counts_from_the_beginning_again(fleet):
    await fleet.send(record("1-7", ts=ago(days=30)))
    repeated = alarm("1-7", ts=ago(minutes=1))  # made once: a new second would make it another record
    for _ in range(2):
        assert (await fleet.send(repeated))["ack"] == ["1-7"]
    assert (await fleet.truck())["severity"] == 3
    assert len(await fleet.alerts()) == 1


async def test_yellow_hour_without_a_clock_is_one_alarm(fleet):
    await fleet.send(record("5-2", ts=NO_CLOCK, rec_type="alarm", wheel="P3-L", **YELLOW))
    await fleet.send(
        record("5-6", ts=NO_CLOCK), *(record(f"5-{i}", ts=NO_CLOCK, **YELLOW) for i in (5, 4, 3))
    )
    assert len(await fleet.alerts()) == 1


async def test_truck_is_moving_red_until_the_alarm_is_over(fleet):
    await fleet.send(alarm("1-2", ts=at("12:00"), rec_type="moving_with_red"))
    await fleet.send(alarm("1-3", ts=at("12:01"), rec_type="state"))
    assert (await fleet.truck())["status_code"] == "moving_red"
    await fleet.send(record("1-4", ts=at("12:02")))
    assert (await fleet.truck())["status_code"] == "ok"


async def test_cabs_over_the_limit_are_told_at_once_to_come_later(fleet, monkeypatch):
    """After an outage hundreds come back together. A long queue would work only for those who have left."""
    crowd = fleet.app.state.ingest
    monkeypatch.setattr(crowd, "INSIDE", 2)
    for _ in range(crowd.AT_ONCE):
        await crowd.turn.acquire()
    waiting = [asyncio.create_task(fleet.send(record(f"1-{n}"))) for n in (1, 2)]
    while crowd.inside < 2:  # noqa: ASYNC110
        await asyncio.sleep(0.01)
    late = await fleet.post({"v": 1, "dev": CAB, "fw": "3.0.0", "recs": [record("1-3")]})
    assert (late.status_code, late.json()) == (503, {"error": "server_busy"})
    assert (await fleet.get("/api/fleet"))["fault_mode"] == "normal"  # the panel does not wait with them

    for _ in range(crowd.AT_ONCE):
        crowd.turn.release()
    assert [answer["ack"] for answer in await asyncio.gather(*waiting)] == [["1-1"], ["1-2"]]
    assert (await fleet.send(record("1-3")))["ack"] == ["1-3"]
    assert crowd.inside == 0
