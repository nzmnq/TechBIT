"""What the server keeps of the records from cabs: history, alarms and the live state of a truck."""

import asyncio
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import select, update

from app.fleet.models import Cab, CabRecord
from tests.fleet_tools import CAB, alarm, record, start

NO_CLOCK = "1970-01-01T00:00:00Z"
YELLOW = {"reason": "TEMP_DELTA_HIGH", "sev": 2, "hot_temp": 75.0}


def at(clock: str) -> str:
    return f"2026-12-20T{clock}:00Z"


def ago(**time) -> datetime:
    return datetime.now(UTC) - timedelta(**time)


def only(unit: str, item: dict) -> dict:
    """The module of the other unit is silent."""
    return item | {"wheels": [wheel for wheel in item["wheels"] if wheel["w"][0] == unit]}


def stale(unit: str, item: dict) -> dict:
    """The module of this unit has been silent for some seconds, so its numbers are old."""
    for wheel in item["wheels"]:
        if wheel["w"][0] == unit:
            wheel["sev"] = 1
    return item


def tractor_alarm(rec_id: str, *, sev: int = 3, **fields) -> dict:
    """The wheel T1-R is hot, and the module of the trailer is silent."""
    reason, temp = ("TEMP_CRITICAL_BRAKE", 118.0) if sev == 3 else ("TEMP_DELTA_HIGH", 75.0)
    shown = {"rec_type": "alarm", "wheel": "T1-R", "reason": reason, "alarmId": 3}
    item = only("T", record(rec_id, **shown | fields))
    item["wheels"][1].update(c=temp, sev=sev)
    return item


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


async def hitches(fleet) -> list[tuple]:
    found = (await fleet.get(f"/api/vehicles/{CAB}"))["hitch_history"]
    return [(item["trailer"], item["from_utc"], item["to_utc"]) for item in found]


async def newest_message(fleet) -> str:
    return (await fleet.get("/api/fleet"))["telegram_recent"][0]["text"]


async def journal(fleet) -> list[tuple]:
    """From the first alarm to the last one."""
    fields = ("rec_id", "wheel", "severity", "reason")
    return [tuple(item[name] for name in fields) for item in reversed(await fleet.alerts())]


async def last_contact(fleet, minutes: int) -> None:
    """A cab that is silent for more than half an hour is offline."""
    async with fleet.sessions() as session:
        then = ago(minutes=minutes)
        (await session.get(Cab, CAB)).seen_at = then
        await session.execute(update(CabRecord).where(CabRecord.dev_id == CAB).values(received_at=then))
        await session.commit()


async def answer(fleet, rec_id: str, label: str = "sensor_cable") -> None:
    [alert_id] = [item["id"] for item in await fleet.alerts() if item["rec_id"] == rec_id]
    response = await fleet.client.post(f"/api/alerts/{alert_id}/label", json={"label": label})
    assert response.status_code == 200, response.text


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


def cut(item: dict, *wheels: str, sev: int = 2) -> dict:
    """The wires of these temperature sensors are cut. The cab only marks the wheels and raises no alarm."""
    for sample in item["wheels"]:
        if sample["w"] in wheels:
            sample.update(c=0.0, sev=sev, open=True)
    return item


def broken(rec_id: str, *, wheel: str = "P3-L", sev: int = 2, **fields) -> dict:
    return cut(record(rec_id, **fields), wheel, sev=sev)


async def test_loose_contact_is_one_alarm_until_it_is_answered(fleet):
    await fleet.send(broken("5-2", ts=at("12:02")), record("5-3", ts=at("12:03")))
    await fleet.send(broken("5-4", ts=at("12:04")))
    assert (await fleet.truck())["status_code"] == "yellow"  # the panel shows it every time
    await fleet.send(record("5-5", ts=at("12:05")))
    assert (await fleet.truck())["status_code"] == "ok"
    [item] = await fleet.alerts()
    assert (item["rec_id"], item["wheel"], item["reason"]) == ("5-2", "P3-L", "SENSOR_WEAK_SIGNAL")
    assert len((await fleet.get("/api/fleet"))["telegram_recent"]) == 1

    answer = await fleet.client.post(f"/api/alerts/{item['id']}/label", json={"label": "sensor_cable"})
    assert answer.status_code == 200
    for n in (6, 8):
        await fleet.send(broken(f"5-{n}", ts=at(f"12:0{n}")), record(f"5-{n + 1}", ts=at(f"12:0{n + 1}")))
    assert [item["rec_id"] for item in await fleet.alerts()] == ["5-6", "5-2"]


@pytest.mark.parametrize(
    "order",
    [range(2, 14), range(13, 1, -1), (2, 3, *range(13, 3, -1))],
    ids=["as it happened", "from the queue", "without signal after the first break"],
)
async def test_loose_contact_is_one_alarm_in_any_order(fleet, order):
    """The queue comes newest first. Its newest record is fine, so every break before it looks like news."""
    for n in order:
        item = record(f"5-{n}", ts=at(f"12:{n:02}"))
        if n % 2 == 0:  # 1: the module itself is silent for some seconds
            item = broken(f"5-{n}", ts=at(f"12:{n:02}"), sev=1 if n % 4 else 2)
        await fleet.send(item)
    [item] = await fleet.alerts()
    assert (item["wheel"], item["reason"]) == ("P3-L", "SENSOR_WEAK_SIGNAL")
    assert (await fleet.truck())["status_code"] == "ok"


async def test_loose_contact_does_not_hide_other_news(fleet):
    hot = {"reason": "TEMP_DELTA_HIGH", "sev": 2, "hot_temp": 75.0}
    await fleet.send(broken("5-10", ts=at("12:10")), record("5-11", ts=at("12:11")))
    await fleet.send(broken("5-20", ts=at("12:20"), wheel="P3-R"), record("5-21", ts=at("12:21")))
    await fleet.send(record("5-30", ts=at("12:30"), **hot), record("5-31", ts=at("12:31")))
    await fleet.send(broken("5-40", ts=at("12:40"), sev=3), record("5-41", ts=at("12:41")))
    await fleet.send(broken("5-50", ts=at("12:50"), trailer="TL_099"))
    assert [item["rec_id"] for item in await fleet.alerts()] == ["5-50", "5-40", "5-30", "5-20", "5-10"]


async def test_loose_contact_is_reported_again_after_half_a_day(fleet):
    for n, clock in ((2, "00:00"), (4, "11:59"), (6, "12:00")):
        await fleet.send(broken(f"5-{n}", ts=at(clock)), record(f"5-{n + 1}", ts=at(clock)))
    assert [item["rec_id"] for item in await fleet.alerts()] == ["5-6", "5-2"]


async def test_loose_contact_of_the_tractor_is_the_same_behind_another_trailer(fleet):
    for n, trailer in ((2, "TL_001"), (4, "TL_002"), (6, "TL_003")):
        await fleet.send(
            broken(f"5-{n}", ts=at(f"12:0{n}"), wheel="T1-R", trailer=trailer),
            record(f"5-{n + 1}", ts=at(f"12:0{n + 1}"), trailer=trailer),
        )
    assert await journal(fleet) == [("5-2", "T1-R", 2, "SENSOR_WEAK_SIGNAL")]

    # A mechanic looks at a wheel of the tractor once, whatever stands behind it.
    await fleet.send(alarm("5-8", ts=at("13:00"), wheel="T1-R", trailer="TL_003"))
    await fleet.send(alarm("5-9", ts=at("14:00"), wheel="T1-R", trailer="TL_001"))
    await answer(fleet, "5-9", "brake_caliper")
    labels = [item["mechanic_label"] for item in await fleet.alerts()]
    assert labels == ["brake_caliper", "brake_caliper", "unreviewed"]


async def test_every_broken_sensor_is_one_alarm(fleet):
    """A record makes one alarm, so the next one tells about the second of two broken sensors."""
    minutes = {
        2: ("T1-R",),
        3: ("T1-R", "P3-L"),
        4: ("P3-L",),
        5: ("T1-L", "P3-L", "P3-R"),
        6: ("T1-L", "P3-L", "P3-R"),
        7: ("T1-L", "P3-L", "P3-R"),
    }
    for n, wheels in minutes.items():
        await fleet.send(cut(record(f"5-{n}", ts=at(f"12:0{n}")), *wheels))
    # The next trailer has the same fault, but the sensor of the tractor is not news.
    for n in (8, 9):
        await fleet.send(cut(record(f"5-{n}", ts=at(f"12:0{n}"), trailer="TL_099"), "T1-L", "P3-L"))
    told = {"5-2": "T1-R", "5-3": "P3-L", "5-5": "T1-L", "5-6": "P3-R", "5-8": "P3-L"}
    assert await journal(fleet) == [(rec_id, w, 2, "SENSOR_WEAK_SIGNAL") for rec_id, w in told.items()]


@pytest.mark.parametrize(
    ("sev", "fields"),
    [(3, {}), (2, {"reason": "ML_BEARING_IMPULSE", "hot_temp": 44.5})],
    ids=["red", "check the bearing"],
)
async def test_sensor_that_breaks_during_an_alarm_of_another_wheel_is_reported(fleet, sev, fields):
    shown = {"sev": sev, "alarmSev": sev} | fields
    await fleet.send(alarm("5-2", ts=at("12:02"), **shown))
    for n in (3, 4):
        await fleet.send(cut(alarm(f"5-{n}", ts=at(f"12:0{n}"), rec_type="state", **shown), "P3-R"))
    first, second = await journal(fleet)
    assert (first[:3], second) == (("5-2", "P3-L", sev), ("5-3", "P3-R", 2, "SENSOR_WEAK_SIGNAL"))
    assert [item["alarm_id"] for item in await fleet.alerts()] == [0, 12]
    text = await newest_message(fleet)
    assert "Колесо: Причіп · вісь 3 · праве (P3-R)\nПричина: Датчик не чути. Перевірте кабель" in text
    assert "ЧЕРВОНА" not in text
    truck = await fleet.truck()
    assert (truck["severity"], truck["hottest_wheel"], truck["reason"]) == (sev, "P3-L", first[3])

    await fleet.send(cut(record("5-5", ts=at("12:05")), "P3-R"))
    assert len(await fleet.alerts()) == 2
    assert (await fleet.truck())["hottest_wheel"] == "P3-R"


@pytest.mark.parametrize(
    ("sev", "named"),
    [(2, "P3-L"), (3, "P3-L"), (3, "T1-R")],
    ids=["yellow", "red", "red beside another alarm"],
)
async def test_broken_sensor_of_a_wheel_in_alarm_is_news_after_the_alarm(fleet, sev, named):
    """Until then the alarm itself sends a person to this wheel."""
    await fleet.send(alarm("5-2", ts=at("12:02"), sev=sev))
    for n in (3, 4):
        state = alarm(f"5-{n}", ts=at(f"12:0{n}"), sev=sev, rec_type="state", wheel=named)
        await fleet.send(cut(state, "P3-L", sev=sev))
    assert [item[0] for item in await journal(fleet)] == ["5-2"]
    for n in (5, 6):
        await fleet.send(broken(f"5-{n}", ts=at(f"12:0{n}")))
    assert (await journal(fleet))[1:] == [("5-5", "P3-L", 2, "SENSOR_WEAK_SIGNAL")]


async def test_answered_alarm_about_a_broken_sensor_does_not_come_back(fleet):
    """The mechanic knows it, but the truck goes on for a week until the wire is repaired."""
    await fleet.send(broken("5-2", ts=at("12:02")))
    await answer(fleet, "5-2")
    await fleet.send(broken("5-3", ts=at("12:03")))
    # The trailer is silent for some minutes, and then once more before the night.
    await fleet.send(only("T", record("5-4", ts=at("12:04"))), broken("5-5", ts=at("12:05")))
    await fleet.send(only("T", record("5-6", ts=at("12:06"))))
    await last_contact(fleet, minutes=600)
    await fleet.send(start("6-1"))
    assert (await fleet.truck())["waiting"]
    await fleet.send(only("T", record("6-2", ts=at("22:02"))), broken("6-3", ts=at("22:03")))
    assert [item[0] for item in await journal(fleet)] == ["5-2"]

    await fleet.send(record("6-4", ts=at("22:04")), broken("6-5", ts=at("22:05")))  # repaired, broken again
    assert [item[0] for item in await journal(fleet)] == ["5-2", "6-5"]


async def test_name_that_comes_later_is_not_another_trailer(fleet):
    """A module sends its wheels at once and its name some seconds later."""
    await fleet.send(broken("5-2", ts=at("12:02"), trailer="?"), broken("5-3", ts=at("12:03")))
    assert (await fleet.truck())["trailer"] == "TL_042"
    assert [item[0] for item in await journal(fleet)] == ["5-2"]
    await fleet.send(broken("5-4", ts=at("12:04"), trailer="TL_099"))
    assert [item[0] for item in await journal(fleet)] == ["5-2", "5-4"]


@pytest.mark.parametrize("told", [{"alarmSev": 2}, {}], ids=["today", "older firmware"])
async def test_alarm_is_as_bad_as_the_wheel_that_it_names(fleet, told):
    """The record carries every wheel, so another one can be worse."""
    yellow = alarm("5-2", ts=ago(minutes=3), **YELLOW, **told)
    yellow["wheels"][1] |= {"c": 118.0, "sev": 3}
    await fleet.send(yellow)
    assert await journal(fleet) == [("5-2", "P3-L", 2, "TEMP_DELTA_HIGH")]
    assert "[УВАГА: РАННЄ ПОПЕРЕДЖЕННЯ]" in await newest_message(fleet)
    assert (await fleet.truck())["severity"] == 3

    await fleet.send(tractor_alarm("5-3", ts=ago(minutes=1), rec_type="module_lost", wheel="P0", **told))
    assert (await journal(fleet))[1][:3] == ("5-3", "P0", 2)
    assert "[ДАТЧИКИ МОВЧАТЬ]" in await newest_message(fleet)
    assert (await fleet.truck())["severity"] == 3


@pytest.mark.parametrize("told", [{"alarmSev": 2}, {}], ids=["today", "older firmware"])
async def test_milder_news_does_not_take_the_place_of_a_red_wheel(fleet, told):
    await fleet.send(tractor_alarm("5-2", ts=at("12:02")))
    yellow = alarm("5-3", ts=at("12:03"), **YELLOW, **told)
    yellow["wheels"][1] |= {"c": 118.0, "sev": 3}
    lost = tractor_alarm("5-4", ts=at("12:04"), rec_type="module_lost", wheel="P0")
    for item in (yellow, lost):
        await fleet.send(item)
        truck = await fleet.truck()
        shown = truck["severity"], truck["hottest_wheel"], truck["reason"]
        assert shown == (3, "T1-R", "TEMP_CRITICAL_BRAKE"), item["id"]
    assert [item[:3] for item in await journal(fleet)][1:] == [("5-3", "P3-L", 2), ("5-4", "P0", 2)]


@pytest.mark.parametrize("known", [True, False], ids=["red before", "first news"])
async def test_calmer_alarm_does_not_end_the_red_one_on_the_screen(fleet, known):
    """The module calms down to yellow and names the wheel anew, but the screen of the driver stays red."""
    if known:
        await fleet.send(tractor_alarm("5-2", ts=at("12:02"), alarmSev=3))
    await fleet.send(tractor_alarm("5-3", ts=at("12:03"), alarmSev=2))
    assert (await journal(fleet))[-1][:3] == ("5-3", "T1-R", 2)
    truck = await fleet.truck()
    assert (truck["severity"], truck["hottest_wheel"]) == (3, "T1-R")


async def test_screen_can_be_redder_than_the_wheels(fleet):
    await fleet.send(tractor_alarm("5-2", ts=at("12:02"), sev=2, rec_type="state", alarmSev=3))
    assert (await fleet.truck())["severity"] == 3


@pytest.mark.parametrize(
    ("told", "severity"),
    [({"alarmSev": 3}, 3), ({"alarmSev": 2}, 2), ({}, 2)],
    ids=["red", "yellow", "older firmware"],
)
async def test_lost_module_is_not_as_bad_as_the_alarm_on_the_screen(fleet, told, severity):
    """Its record names the module, but the alarm in it is the one that the driver sees."""
    await fleet.send(only("T", alarm("5-2", ts=at("12:02"), rec_type="module_lost", wheel="P0", **told)))
    assert [item[:3] for item in await journal(fleet)] == [("5-2", "P0", 2)]
    assert (await fleet.truck())["severity"] == severity


@pytest.mark.parametrize("told", [{"alarmSev": 2}, {"alarmId": 0}], ids=["yellow now", "over"])
async def test_lost_module_does_not_keep_an_alarm_that_the_driver_has_answered(fleet, told):
    await fleet.send(alarm("5-2", ts=at("12:02"), alarmSev=3))
    await fleet.send(only("T", alarm("5-3", ts=at("12:05"), rec_type="module_lost", wheel="P0", **told)))
    assert (await fleet.truck())["severity"] == 2


@pytest.mark.parametrize(
    ("told", "severity"), [({"alarmSev": 2}, 2), ({}, 3)], ids=["today", "older firmware"]
)
async def test_alarm_of_another_truck_is_not_judged_by_our_own_wheel(fleet, told, severity):
    foreign = alarm("5-2", unbound=True, trailer="TL_999", **YELLOW, **told)
    foreign["wheels"][1]["sev"] = 3
    await fleet.send(foreign)
    assert [item["severity"] for item in await fleet.alerts()] == [severity]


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
    await fleet.send(
        record("1-2", ts=at("12:00")),
        record("1-3", ts=at("12:01")),
        record("1-4", ts=at("12:30"), rec_type="trailer_changed", trailer="TL_099"),
    )
    first = ("TL_042", at("12:00"), at("12:30"))
    assert await hitches(fleet) == [("TL_099", at("12:30"), None), first]
    await fleet.send(record("0-5", ts=at("12:15")))  # late, with the trailer that is already gone
    assert (await fleet.truck())["trailer"] == "TL_099"
    await fleet.send(record("1-6", ts=at("13:00"), trailer=""))
    assert await hitches(fleet) == [("TL_099", at("12:30"), at("13:00")), first]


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


async def test_red_alarm_that_the_driver_has_answered_can_go_on_as_yellow(fleet):
    """The wheels of a silent module are missing, so only the alarm itself says how bad it is now."""
    knock = {"reason": "ML_BEARING_IMPULSE"}
    await fleet.send(alarm("5-2", ts=at("12:02"), alarmSev=3, **knock))
    await fleet.send(alarm("5-3", ts=at("12:03"), alarmSev=3, rec_type="moving_with_red", **knock))
    for n, sev, status in ((4, 3, "moving_red"), (5, 2, "yellow"), (6, 2, "yellow")):
        shown = alarm(f"5-{n}", ts=at(f"12:0{n}"), alarmSev=sev, rec_type="state", **knock)
        await fleet.send(only("T", shown))
        truck = await fleet.truck()
        assert (truck["status_code"], truck["severity"]) == (status, sev), shown["id"]
        assert (truck["hottest_wheel"], truck["reason"]) == ("P3-L", "ML_BEARING_IMPULSE")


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


@pytest.mark.parametrize("told", [{"alarmSev": 2}, {}], ids=["today", "older firmware"])
async def test_yellow_of_one_module_does_not_end_the_red_of_a_silent_one(fleet, told):
    await fleet.send(alarm("5-10", ts=ago(minutes=9)))
    await fleet.send(tractor_alarm("5-11", ts=ago(minutes=5), sev=2, **told))
    truck = await fleet.truck()
    assert (truck["severity"], truck["hottest_wheel"], truck["reason"]) == (3, "P3-L", "TEMP_CRITICAL_BRAKE")
    await fleet.send(only("T", alarm("5-12", ts=ago(minutes=4), rec_type="state")))
    assert (await fleet.truck())["severity"] == 3


async def test_next_yellow_alarm_takes_the_place_of_a_yellow_one(fleet):
    await fleet.send(alarm("5-2", ts=at("12:02"), **YELLOW))
    await fleet.send(tractor_alarm("5-3", ts=at("12:03"), sev=2))
    truck = await fleet.truck()
    assert (truck["severity"], truck["hottest_wheel"]) == (2, "T1-R")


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


# A cab that has not heard a module yet has no name for it. Some firmware then makes up one that looks real.

GUESSES = pytest.mark.parametrize(
    "guess",
    [{"tractor": "TR_F00", "trailer": "TL_100"}, {"tractor": "", "trailer": "?"}],
    ids=["made-up names", "unknown names"],
)


@GUESSES
async def test_first_record_after_power_on_says_nothing_about_the_truck(fleet, guess):
    await fleet.send(start("2-1", **guess))
    truck = await fleet.truck()
    assert (truck["waiting"], truck["online"], truck["total_records"]) == (True, True, 1)
    assert (truck["tractor"], truck["trailer"], truck["kmh"], truck["last_rec_utc"]) == (CAB, "", None, "")
    assert (await history(fleet), await hitches(fleet), await fleet.alerts()) == ([], [], [])

    await fleet.send(record("2-2", ts=at("12:01"), tractor="TR_01", trailer="TL_001"))
    truck = await fleet.truck()
    assert (truck["waiting"], truck["kmh"], truck["last_rec_utc"]) == (False, 78, at("12:01"))
    assert (truck["tractor"], truck["trailer"]) == ("TR_01", "TL_001")
    assert (await history(fleet), await hitches(fleet)) == (["2-2"], [("TL_001", at("12:01"), None)])
    async with fleet.sessions() as session:
        first = select(CabRecord.tractor, CabRecord.trailer).where(CabRecord.rec_id == "2-1")
        assert (await session.execute(first)).one()._asdict() == guess  # the record keeps what was sent


async def picture(fleet) -> dict:
    """The truck without what every contact changes."""
    contact = ("last_seen_utc", "age_sec", "total_records")
    return {name: value for name, value in (await fleet.truck()).items() if name not in contact}


async def test_cab_that_was_off_for_long_waits_for_new_data(fleet):
    await fleet.send(record("2-5", ts=at("12:00")))
    await last_contact(fleet, minutes=31)
    await fleet.send(start("3-1"))
    truck = await fleet.truck()
    assert (truck["waiting"], truck["status_code"], truck["last_rec_utc"]) == (True, "ok", "")
    assert (truck["kmh"], truck["vbus"], truck["max_temp_c"], truck["wheels"]) == (None, None, None, [])
    # It is still the same truck in the same place.
    assert (truck["tractor"], truck["trailer"], truck["lat"]) == ("TR_001", "TL_042", 49.8412)
    assert await hitches(fleet) == [("TL_042", at("12:00"), None)]

    await fleet.send(record("3-2", ts=at("20:00")))
    truck = await fleet.truck()
    assert (truck["waiting"], truck["kmh"], truck["last_rec_utc"]) == (False, 78, at("20:00"))


@GUESSES
async def test_short_restart_keeps_the_picture_without_the_speed(fleet, guess):
    await fleet.send(start("1-1"), record("16-9", ts=at("12:00")))
    before = await picture(fleet)
    assert (before["kmh"], before["last_rec_utc"], len(before["wheels"])) == (78, at("12:00"), 4)
    # The second time its memory was erased too, so it counts its starts from the beginning.
    for rec_id in ("17-1", "1-1"):
        await fleet.send(start(rec_id, vbus=4.9, **guess))
        assert await picture(fleet) == before | {"kmh": None}
    assert (await history(fleet), await hitches(fleet)) == (["16-9"], [("TL_042", at("12:00"), None)])
    await fleet.send(record("17-2", ts=at("12:05")))
    assert (await fleet.truck())["kmh"] == 78


@pytest.mark.parametrize("silence", [0, 31])
@pytest.mark.parametrize("sev", [2, 3])
async def test_alarm_stays_when_the_cab_starts_again(fleet, sev, silence):
    await fleet.send(alarm("2-5", sev=sev))
    before = await picture(fleet)
    assert (before["severity"], before["waiting"]) == (sev, False)
    await last_contact(fleet, minutes=silence)
    await fleet.send(start("3-1"))
    assert await picture(fleet) == before | {"kmh": None}


async def test_red_alarm_of_a_silent_module_outlives_a_restart(fleet):
    """The cab does not remember it, but nobody has measured the hot wheel since."""
    await fleet.send(alarm("16-7", ts=at("12:00")), alarm("16-8", ts=at("12:01"), rec_type="moving_with_red"))
    await fleet.send(only("T", alarm("16-9", ts=at("12:04"), rec_type="module_lost")) | {"wheel": "P0"})
    for item in (
        only("T", record("17-1", ts=at("12:05"))),
        only("T", record("17-2", ts=at("12:06"), rec_type="module_lost", wheel="P0")),
        tractor_alarm("17-3", ts=at("12:07"), sev=2, alarmSev=2),
        tractor_alarm("17-4", ts=at("12:08"), sev=2, alarmSev=2, rec_type="state"),
        record("17-5", ts=at("12:09")) | {"wheels": []},
        stale("P", record("17-6", ts=at("12:10"))),
    ):
        await fleet.send(item)
        truck = await fleet.truck()
        assert (truck["status_code"], truck["severity"]) == ("moving_red", 3), item["id"]
        assert (truck["hottest_wheel"], truck["reason"]) == ("P3-L", "TEMP_CRITICAL_BRAKE"), item["id"]
        assert [wheel["w"] for wheel in truck["wheels"]] == [wheel["w"] for wheel in item["wheels"]]
    await fleet.send(record("17-7", ts=at("12:11")))
    truck = await fleet.truck()
    assert (truck["status_code"], truck["severity"], truck["reason"]) == ("ok", 0, "NORMAL")


@pytest.mark.parametrize("sev", [0, 2], ids=["calm", "another alarm"])
async def test_answered_red_alarm_does_not_outlive_a_restart(fleet, sev):
    await fleet.send(alarm("16-7", ts=at("12:00")), only("T", record("17-1", ts=at("12:05"))))
    assert (await fleet.truck())["severity"] == 3
    await answer(fleet, "16-7", "brake_caliper")
    calm = only("T", record("17-2", ts=at("12:06")))
    await fleet.send(tractor_alarm("17-2", ts=at("12:06"), sev=sev) if sev else calm)
    assert (await fleet.truck())["severity"] == sev


async def test_answer_about_another_truck_does_not_end_the_own_red_alarm(fleet):
    await fleet.send(alarm("16-7", ts=at("12:00")))
    await fleet.send(alarm("16-8", ts=at("12:01"), trailer="TL_999", unbound=True))
    await answer(fleet, "16-8", "brake_caliper")
    await fleet.send(only("T", record("17-1", ts=at("12:05"))))
    assert (await fleet.truck())["severity"] == 3


@pytest.mark.parametrize(
    ("waited", "severity"),
    [
        (record("16-9", ts=ago(minutes=28)), 0),
        (tractor_alarm("16-9", ts=ago(minutes=28), sev=2, rec_type="state"), 0),
        (tractor_alarm("16-9", ts=ago(minutes=28), rec_type="state"), 3),
        (only("T", record("16-9", ts=ago(minutes=28), wheel="P3-L", alarmId=12)), 3),
        (record("16-5", ts=NO_CLOCK), 3),
    ],
    ids=["calm", "only a yellow one", "another red one", "the module fell silent", "from before the alarm"],
)
async def test_queue_can_tell_that_the_red_alarm_was_over_before_the_restart(fleet, waited, severity):
    """After a time without signal the alarm comes first, then the newest states and then how it ended."""
    await fleet.send(alarm("16-7", ts=ago(minutes=30)))
    await fleet.send(only("T", record("17-2", ts=ago(minutes=2))))
    assert (await fleet.truck())["severity"] == 3
    await fleet.send(waited)
    await fleet.send(only("T", record("17-3", ts=ago(minutes=1))))
    assert (await fleet.truck())["severity"] == severity


@pytest.mark.parametrize(
    "news",
    [{"trailer": ""}, {"trailer": "TL_099", "rec_type": "trailer_changed"}],
    ids=["no trailer", "another trailer"],
)
async def test_red_alarm_of_a_trailer_leaves_with_it(fleet, news):
    await fleet.send(alarm("16-7", ts=at("12:00")), only("T", record("17-1", ts=at("12:05"))))
    assert (await fleet.truck())["severity"] == 3
    await fleet.send(only("T", record("17-2", ts=at("12:06"), **news)))
    assert (await fleet.truck())["severity"] == 0

    await fleet.send(tractor_alarm("17-3", ts=at("12:10"), trailer=news["trailer"]))
    await fleet.send(only("P", record("18-1", ts=at("12:15"), rec_type="trailer_changed")))
    truck = await fleet.truck()
    assert (truck["trailer"], truck["severity"], truck["hottest_wheel"]) == ("TL_042", 3, "T1-R")


async def test_alarm_ends_within_its_own_start(fleet):
    """Then alarmId 0 is the answer of the driver. An older alarm of the same wheel changes nothing."""
    await fleet.send(alarm("16-7", ts=at("10:00")), record("16-8", ts=at("10:01")))
    await fleet.send(alarm("17-2", ts=at("12:00")), only("T", record("17-3", ts=at("12:05"))))
    assert (await fleet.truck())["severity"] == 0


@pytest.mark.parametrize(
    "yellow",
    [alarm("16-7", **YELLOW), only("T", record("16-7", rec_type="module_lost", wheel="P0"))],
    ids=["warm wheel", "silent trailer"],
)
async def test_yellow_alarm_does_not_outlive_a_restart(fleet, yellow):
    await fleet.send(yellow)
    assert (await fleet.truck())["severity"] == 2
    await fleet.send(only("T", record("17-1", ts=at("12:05"))))
    assert (await fleet.truck())["severity"] == 0


@pytest.mark.parametrize("silence", [0, 31])
async def test_queue_from_before_the_restart_is_not_the_live_state(fleet, silence):
    """The truck had no signal, so the server did not know the last records before its cab started again."""
    await fleet.send(record("2-5", ts=at("12:00")))
    await last_contact(fleet, minutes=silence)
    await fleet.send(start("3-1"))
    before = await picture(fleet)
    assert (before["waiting"], before["kmh"]) == (silence > 30, None)
    # The cab sends its alarms first and then the states, the newest one before the others.
    await fleet.send(alarm("2-7", ts=at("12:10")))
    await fleet.send(record("2-9", ts=at("12:20"), hot_temp=90.0), record("2-8", ts=at("12:19")))
    assert await picture(fleet) == before
    assert [item["rec_id"] for item in await fleet.alerts()] == ["2-7"]

    await fleet.send(record("3-2", ts=at("12:30")))
    truck = await fleet.truck()
    assert (truck["waiting"], truck["severity"], truck["last_rec_utc"]) == (False, 0, at("12:30"))


async def test_alarm_from_the_queue_stays_until_the_next_measurement(fleet):
    await fleet.send(record("2-5", ts=at("12:00")))
    await last_contact(fleet, minutes=31)
    await fleet.send(alarm("2-7", ts=at("12:10")))
    await fleet.send(start("3-1"), record("2-9", ts=at("12:20")))
    truck = await fleet.truck()
    assert (truck["severity"], truck["kmh"], truck["last_rec_utc"]) == (3, None, at("12:10"))
    await fleet.send(record("3-2", ts=at("12:30")))
    assert (await fleet.truck())["severity"] == 0


async def test_cab_with_erased_memory_does_not_wait_for_its_old_number(fleet):
    await fleet.send(start("1-1"), record("16-9", ts=at("12:00")))
    await last_contact(fleet, minutes=31)
    await fleet.send(start("1-1", vbus=4.9))
    assert (await fleet.truck())["waiting"]
    await fleet.send(record("1-2", ts=at("12:40")))
    truck = await fleet.truck()
    assert (truck["waiting"], truck["last_rec_utc"]) == (False, at("12:40"))


async def test_erased_memory_can_begin_with_the_same_first_record(fleet):
    """An empty first record is the same every time, so then the server does not see the new start."""
    await fleet.send(start("1-1"), start("16-1"), record("16-2", ts=ago(minutes=1)))
    await fleet.send(start("1-1"))
    await fleet.send(alarm("1-2", ts=ago(minutes=-1)))
    assert (await fleet.truck())["severity"] == 3


async def test_queue_can_outlive_the_erased_memory(fleet):
    """The start before the erase had no signal, so its first record comes after the one of the new start."""
    await fleet.send(record("16-2", ts=at("12:00")))
    await fleet.send(
        record("1-2", ts=at("14:05")),
        record("1-1", ts=at("14:04")),
        record("17-2", ts=at("14:01")),
        record("17-1", ts=at("14:00")),
    )
    await fleet.send(alarm("1-3", ts=at("14:06")))
    truck = await fleet.truck()
    assert (truck["severity"], truck["last_rec_utc"]) == (3, at("14:06"))


async def test_evening_without_a_clock_is_not_the_live_state(fleet):
    """All of these get the time of receipt, so only the order of the starts can tell them apart."""
    await fleet.send(record("16-2", ts=at("12:00")))
    await last_contact(fleet, minutes=600)
    await fleet.send(start("18-1"), *(record(f"17-{n}", ts=NO_CLOCK, hot_temp=66.0) for n in (9, 8)))
    truck = await fleet.truck()
    assert (truck["waiting"], truck["max_temp_c"]) == (True, None)


async def test_alarm_of_another_truck_does_not_end_a_long_silence(fleet):
    """It waits in the queue before the states, so in the morning the cab sends it first."""
    await fleet.send(record("16-2", ts=at("12:00"), hot_temp=66.0))
    await last_contact(fleet, minutes=600)
    await fleet.send(alarm("17-2", ts=at("22:00"), unbound=True))
    await fleet.send(start("17-1"))
    truck = await fleet.truck()
    assert (truck["waiting"], truck["max_temp_c"], truck["wheels"]) == (True, None, [])


async def test_first_record_does_not_unhitch_the_trailer(fleet):
    await fleet.send(record("2-5", ts=at("12:00")))
    await fleet.send(start("3-1", tractor="", trailer=""))
    assert (await fleet.truck())["trailer"] == "TL_042"
    assert await hitches(fleet) == [("TL_042", at("12:00"), None)]
    await fleet.send(only("T", record("3-2", ts=at("12:05"), trailer="")))
    assert (await fleet.truck())["trailer"] == ""
    assert await hitches(fleet) == [("TL_042", at("12:00"), at("12:05"))]


async def test_cab_that_hears_nothing_waits_until_it_calls_the_modules_lost(fleet):
    quiet = {"tractor": "TR_F00", "trailer": "TL_100", "wheels": []}
    await fleet.send(start("2-1"))
    await fleet.send(record("2-2", ts=at("12:01"), **quiet))
    truck = await fleet.truck()
    assert (truck["waiting"], truck["kmh"], truck["last_rec_utc"]) == (True, None, "")

    await fleet.send(record("2-3", ts=at("12:02"), rec_type="module_lost", wheel="T0", **quiet))
    truck = await fleet.truck()
    assert (truck["waiting"], truck["status_code"], truck["hottest_wheel"]) == (False, "yellow", "T0")
    assert (truck["tractor"], truck["trailer"], truck["kmh"]) == (CAB, "?", 78)
    [lost] = await fleet.alerts()
    assert (lost["tractor"], lost["trailer"]) == ("", "?")
    assert f"Машина: DAF XF ({CAB}) · причіп без номера" in await newest_message(fleet)

    await fleet.send(record("2-4", ts=at("12:03"), **quiet))
    truck = await fleet.truck()
    assert (truck["waiting"], truck["status_code"], truck["wheels"]) == (False, "ok", [])
    assert await hitches(fleet) == []


@pytest.mark.parametrize(
    ("told", "status"),
    [({"alarmSev": 3}, "red"), ({"alarmSev": 2}, "yellow"), ({}, "yellow")],
    ids=["red", "yellow", "older firmware"],
)
async def test_alarm_of_a_silent_module_does_not_wait_for_wheels(fleet, told, status):
    """The cab still shows an alarm, and this server has never heard of the truck before."""
    await fleet.send(alarm("5-7", rec_type="state", wheels=[], **told))
    truck = await fleet.truck()
    assert (truck["waiting"], truck["status_code"], truck["hottest_wheel"]) == (False, status, "P3-L")


@GUESSES
async def test_trailer_gets_its_name_when_it_is_heard(fleet, guess):
    silent = {"trailer": guess["trailer"]}
    await fleet.send(start("2-1", **guess))
    await fleet.send(only("T", record("2-2", ts=at("12:01"), **silent)))
    truck = await fleet.truck()
    assert (truck["tractor"], truck["trailer"], truck["status_code"]) == ("TR_001", "?", "ok")
    await fleet.send(only("T", record("2-3", ts=at("12:02"), rec_type="module_lost", wheel="P0", **silent)))
    [lost] = await fleet.alerts()
    assert (lost["tractor"], lost["trailer"]) == ("TR_001", "?")
    assert "Машина: DAF XF (TR_001) · причіп без номера" in await newest_message(fleet)
    assert await hitches(fleet) == []

    await fleet.send(record("2-7", ts=at("12:06"), trailer="TL_001"))
    assert (await fleet.truck())["trailer"] == "TL_001"
    # The driver confirms another trailer on the screen before its sensors are heard.
    await fleet.send(only("T", record("2-9", ts=at("12:30"), rec_type="trailer_changed", trailer="TL_002")))
    await fleet.send(only("T", record("2-10", ts=at("12:31"), trailer="TL_002")))
    assert (await fleet.truck())["trailer"] == "TL_002"
    assert await hitches(fleet) == [("TL_002", at("12:30"), None), ("TL_001", at("12:06"), at("12:30"))]


async def test_trailer_that_is_silent_now_gets_its_name_from_the_queue(fleet):
    """On the first trip it was heard only without a signal, and an alarm is sent before the states."""
    named = {"trailer": "TL_001"}
    await fleet.send(only("T", record("1-20", ts=at("10:20"), rec_type="module_lost", wheel="P0", **named)))
    assert (await fleet.truck())["trailer"] == "?"
    await fleet.send(record("1-19", ts=at("10:19"), **named), record("1-18", ts=at("10:18"), **named))
    truck = await fleet.truck()
    assert (truck["trailer"], truck["last_rec_utc"]) == ("TL_001", at("10:20"))
    assert await hitches(fleet) == [("TL_001", at("10:19"), None)]


async def test_trailer_that_left_before_there_was_a_signal_stays_away(fleet):
    await fleet.send(only("T", record("1-20", ts=at("10:20"), trailer="")))
    await fleet.send(record("1-19", ts=at("10:19"), trailer="TL_001"))
    assert (await fleet.truck())["trailer"] == ""
    assert await hitches(fleet) == []


async def test_queue_does_not_bring_back_a_trailer_that_has_left(fleet):
    await fleet.send(record("1-2", ts=at("10:00"), trailer="TL_001"))
    await fleet.send(only("T", record("1-8", ts=at("11:00"), trailer="")))
    await fleet.send(only("T", record("1-9", ts=at("11:10"), trailer="?")))
    await fleet.send(record("1-5", ts=at("10:30"), trailer="TL_001"))
    assert (await fleet.truck())["trailer"] == "?"
    assert await hitches(fleet) == [("TL_001", at("10:00"), at("11:00"))]


@GUESSES
async def test_silent_trailer_keeps_the_name_that_was_heard(fleet, guess):
    lost = {"rec_type": "module_lost", "wheel": "P0"}
    silent = {"trailer": guess["trailer"]}
    await fleet.send(record("2-5", ts=at("12:00")), record("2-7", ts=at("12:03"), **lost))
    await fleet.send(start("3-1", **guess))
    await fleet.send(
        only("T", record("3-2", ts=at("12:05"), **silent)),
        only("T", record("3-3", ts=at("12:06"), **lost, **silent)),
    )
    assert (await fleet.truck())["trailer"] == "TL_042"
    assert await hitches(fleet) == [("TL_042", at("12:00"), None)]
    assert "Машина: DAF XF (TR_001) · TL_042" in await newest_message(fleet)

    # The next trailer does not take over the alarms of this one.
    await fleet.send(record("3-9", ts=at("13:00"), rec_type="trailer_changed", trailer="TL_099"))
    assert [item["trailer"] for item in await fleet.alerts()] == ["TL_099", "TL_042", "TL_042"]
    second = (await fleet.alerts())[1]["id"]
    answer = await fleet.client.post(f"/api/alerts/{second}/label", json={"label": "sensor_cable"})
    assert (answer.status_code, answer.json()["alert"]["trailer"]) == (200, "TL_042")
    labels = [item["mechanic_label"] for item in await fleet.alerts()]
    assert labels == ["unreviewed", "sensor_cable", "sensor_cable"]  # one silent trailer, one answer


@GUESSES
async def test_late_alarm_has_the_trailer_of_its_own_time(fleet, guess):
    await fleet.send(record("2-5", ts=at("12:00")))
    await fleet.send(record("2-9", ts=at("13:00"), rec_type="trailer_changed", trailer="TL_099"))
    lost = {"rec_type": "module_lost", "wheel": "P0", "trailer": guess["trailer"]}
    await fleet.send(only("T", record("2-7", ts=at("12:30"), **lost)))
    await fleet.send(only("T", record("1-7", ts=at("11:30"), **lost)))  # the journal begins later
    assert [item["trailer"] for item in await fleet.alerts()] == ["?", "TL_042", "TL_099"]
    assert (await fleet.truck())["trailer"] == "TL_099"


async def test_alarm_keeps_its_trailer_when_the_clock_goes_back(fleet):
    await fleet.send(record("5-10", ts=at("12:00")))
    lost = record("5-11", ts=at("12:30"), rec_type="module_lost", wheel="P0", trailer="TL_100")
    await fleet.send(only("T", lost))
    await fleet.send(record("5-12", ts=at("12:10"), rec_type="trailer_changed", trailer="TL_099"))
    assert [item["trailer"] for item in await fleet.alerts()] == ["TL_099", "TL_042"]


async def test_trailer_is_in_the_journal_while_the_tractor_is_silent(fleet):
    await fleet.send(only("P", record("2-2", ts=at("12:00"), tractor="TR_F00")))
    truck = await fleet.truck()
    assert (truck["tractor"], truck["trailer"]) == (CAB, "TL_042")
    await fleet.send(record("2-3", ts=at("12:01")))
    assert (await fleet.truck())["tractor"] == "TR_001"
    [hitch] = (await fleet.get(f"/api/vehicles/{CAB}"))["hitch_history"]
    assert (hitch["tractor"], hitch["from_utc"], hitch["to_utc"]) == ("TR_001", at("12:00"), None)


async def test_choice_of_a_trailer_is_not_a_measurement(fleet):
    choice = {"rec_type": "trailer_changed", "tractor": "", "trailer": "TL_050", "wheels": []}
    await fleet.send(start("2-1"), record("2-2", ts=at("12:00"), **choice))
    truck = await fleet.truck()
    assert (truck["waiting"], truck["trailer"], truck["kmh"]) == (True, "TL_050", None)
    assert await hitches(fleet) == [("TL_050", at("12:00"), None)]


async def test_wheels_without_data_do_not_prove_a_name(fleet):
    """Firmware 3.0 lists them too. There 3 means a healthy wheel and 1 a wheel that has sent nothing."""
    item = record("2-2", trailer="TL_100")
    for wheel in item["wheels"]:
        wheel.update({"sev": 3} if wheel["w"][0] == "T" else {"c": 0.0, "sev": 1})
    await fleet.send(item)
    truck = await fleet.truck()
    assert (truck["tractor"], truck["trailer"], truck["status_code"]) == ("TR_001", "?", "ok")
    assert await hitches(fleet) == []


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
