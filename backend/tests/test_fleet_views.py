"""The JSON of the panel: what a dispatcher sees about trucks, their history and alarms."""

import json
from datetime import UTC, datetime, timedelta
from itertools import pairwise

import pytest

from app.fleet import views
from app.fleet.models import Cab
from tests.fleet_tools import CAB, alarm, record, start

PHONE = "+380671234567"


def ago(minutes: float) -> datetime:
    # Half a minute away from a whole number of minutes, so nothing leaves the last hour while a test runs.
    return datetime.now(UTC).replace(microsecond=0) - timedelta(minutes=minutes, seconds=-30)


async def test_truck_history_and_alarm_have_every_field_that_the_panel_reads(fleet):
    await fleet.client.patch(f"/api/devices/{CAB}", json={"driver_phone": PHONE})
    red = alarm("17-9", ts="2026-12-20T12:00:07Z", vbus=4.5)
    await fleet.send(red)

    wheels = [
        {"w": "T1-L", "c": 41.0, "vib": 0, "sev": 0, "open": False, "silent": False},
        {"w": "T1-R", "c": 41.5, "vib": 0, "sev": 0, "open": False, "silent": False},
        {"w": "P3-L", "c": 118.0, "vib": 2, "sev": 3, "open": False, "silent": False},
        {"w": "P3-R", "c": 43.0, "vib": 0, "sev": 0, "open": False, "silent": False},
    ]
    detail = await fleet.get(f"/api/vehicles/{CAB}")
    truck = detail["vehicle"]
    seen = truck.pop("last_seen_utc")
    assert datetime.strptime(seen, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=UTC) > ago(2)
    assert 0 <= truck.pop("age_sec") < 60
    assert truck == {
        "dev_id": CAB,
        "fleet_name": "Львів-Транс",
        "label": "DAF XF",
        "driver_phone": PHONE,
        "fw": "3.0.0",
        "tractor": "TR_001",
        "trailer": "TL_042",
        "last_rec_utc": "2026-12-20T12:00:07Z",
        "online": True,
        "waiting": False,
        "lat": 49.8412,
        "lon": 23.8124,
        "kmh": 78,
        "vbus": 4.5,
        "low_vbus": True,
        "severity": 3,
        "moving_with_red": False,
        "status_code": "red",
        "priority": 1,
        "max_temp_c": 118.0,
        "max_delta_c": 75.0,
        "hottest_wheel": "P3-L",
        "reason": "TEMP_CRITICAL_BRAKE",
        "reason_uk": "Колесо перегріте. Можливо, заклинило гальмо",
        "muted": False,
        "wheels": wheels,
        "total_records": 1,
        "enabled": True,
        "simulated": False,
    }
    assert detail["history"] == [
        {
            "rec_id": "17-9",
            "ts_utc": "2026-12-20T12:00:07Z",
            "type": "alarm",
            "lat": 49.8412,
            "lon": 23.8124,
            "kmh": 78,
            "vbus": 4.5,
            "severity": 3,
            "max_temp_c": 118.0,
            "max_delta_c": 75.0,
            "hottest_wheel": "P3-L",
            "wheels": wheels,
        }
    ]
    [item] = detail["alerts"]
    assert await fleet.alerts() == [item]
    assert item == {
        "id": 1,
        "dev_id": CAB,
        "rec_id": "17-9",
        "ts_utc": "2026-12-20T12:00:07Z",
        "received_utc": seen,
        "fleet_name": "Львів-Транс",
        "tractor": "TR_001",
        "trailer": "TL_042",
        "unbound": False,
        "simulated": False,
        "muted": False,
        "type": "alarm",
        "alarm_id": 12,
        "severity": 3,
        "wheel": "P3-L",
        "wheel_uk": "Причіп · вісь 3 · ліве (P3-L)",
        "reason": "TEMP_CRITICAL_BRAKE",
        "reason_uk": "Колесо перегріте. Можливо, заклинило гальмо",
        "max_temp_c": 118.0,
        "max_delta_c": 75.0,
        "wheel_c": 118.0,
        "pair_c": 43.0,
        "kmh": 78,
        "lat": 49.8412,
        "lon": 23.8124,
        "mechanic_label": "unreviewed",
        "mechanic_note": "",
        "labeled_by": "",
        "labeled_utc": "",
    }


async def test_truck_that_has_measured_nothing_is_waiting(fleet):
    await fleet.send(start("1-1"))
    detail = await fleet.get(f"/api/vehicles/{CAB}")
    assert (detail["history"], detail["hitch_history"], detail["alerts"]) == ([], [], [])
    truck = detail["vehicle"]
    assert truck.pop("last_seen_utc") and 0 <= truck.pop("age_sec") < 60
    assert truck == {
        "dev_id": CAB,
        "fleet_name": "Львів-Транс",
        "label": "DAF XF",
        "driver_phone": "",
        "fw": "3.0.0",
        "tractor": CAB,
        "trailer": "",
        "last_rec_utc": "",
        "online": True,
        "waiting": True,
        "lat": None,
        "lon": None,
        "kmh": None,
        "vbus": None,
        "low_vbus": False,
        "severity": 0,
        "moving_with_red": False,
        "status_code": "ok",
        "priority": 3,
        "max_temp_c": None,
        "max_delta_c": 0.0,
        "hottest_wheel": "",
        "reason": "NORMAL",
        "reason_uk": "Норма",
        "muted": False,
        "wheels": [],
        "total_records": 1,
        "enabled": True,
        "simulated": False,
    }

    async with fleet.sessions() as session:
        (await session.get(Cab, CAB)).seen_at = ago(31.5)
        await session.commit()
    truck = await fleet.truck()
    assert (truck["waiting"], truck["online"], truck["status_code"]) == (False, False, "offline")


async def test_cab_that_never_reported_is_only_in_the_registry(fleet):
    assert (await fleet.get("/api/fleet"))["vehicles"] == []
    assert (await fleet.client.get(f"/api/vehicles/{CAB}")).status_code == 404
    [cab] = (await fleet.get("/api/devices"))["devices"]
    assert cab.pop("created_utc") and cab.pop("updated_utc")
    assert cab == {
        "dev_id": CAB,
        "key_hint": fleet.keys[CAB][-4:],
        "fleet_name": "Львів-Транс",
        "label": "DAF XF",
        "driver_phone": "",
        "enabled": True,
        "simulated": False,
        "fw": "",
        "tractor": "",
        "trailer": "",
        "last_seen_utc": "",
        "online": False,
        "total_records": 0,
        "severity": 0,
    }


async def test_trucks_in_trouble_come_first_and_are_counted(fleet):
    assert (await fleet.get("/api/fleet"))["counts"] == dict(red=0, yellow=0, ok=0, offline=0, total=0)
    await fleet.add("CAB_OFF")  # known, but not a single record yet
    trucks = {
        "SILENT": [record("1-2", hot_temp=90.0)],
        "COOL": [record("1-2", hot_temp=44.0)],
        "NEW": [start("1-1")],
        "WARM": [record("1-2", hot_temp=60.0)],
        "YELLOW": [alarm("1-2", sev=2, reason="TEMP_DELTA_HIGH", hot_temp=75.0)],
        "RED": [alarm("1-2")],
        "DRIVES": [alarm("1-2", ts="2026-12-20T11:59:00Z"), alarm("1-3", rec_type="moving_with_red")],
        "DELETED": [alarm("1-2")],
    }
    for dev_id, records in trucks.items():
        await fleet.add(dev_id)
        await fleet.send(*records, dev_id=dev_id)
    async with fleet.sessions() as session:
        (await session.get(Cab, "SILENT")).seen_at = ago(31.5)
        (await session.get(Cab, "COOL")).seen_at = ago(28.5)
        await session.commit()
    await fleet.client.delete("/api/devices/DELETED")
    await fleet.client.patch("/api/devices/WARM", json={"enabled": False})
    first = (await fleet.alerts())[-1]["id"]
    await fleet.client.post(f"/api/alerts/{first}/label", json={"label": "bearing"})

    shown = await fleet.get("/api/fleet")
    assert [(v["dev_id"], v["status_code"]) for v in shown["vehicles"]] == [
        ("DRIVES", "moving_red"),
        ("RED", "red"),
        ("YELLOW", "yellow"),
        ("WARM", "ok"),
        ("COOL", "ok"),
        ("NEW", "ok"),
        ("SILENT", "offline"),
    ]
    assert shown["counts"] == dict(red=2, yellow=1, ok=3, offline=1, total=7)
    # YELLOW is answered. The alarm of the deleted truck still waits for its answer.
    assert (shown["unreviewed_alerts"], shown["labeled_alerts"]) == (4, 1)
    assert len((await fleet.get("/api/alerts?unreviewed=1"))["alerts"]) == 4
    # CAB, CAB_OFF and six more: neither the deleted cab nor the switched off one.
    assert shown["registered_devices"] == 8


async def test_changed_trailer_is_neither_unreviewed_nor_labeled(fleet):
    await fleet.send(record("1-2"), record("1-3", rec_type="trailer_changed", trailer="TL_099"))
    shown = await fleet.get("/api/fleet")
    assert (shown["unreviewed_alerts"], shown["labeled_alerts"]) == (0, 0)
    [item] = await fleet.alerts()
    assert (item["type"], item["severity"]) == ("trailer_changed", 0)
    assert (await fleet.get("/api/alerts?unreviewed=1"))["alerts"] == []


async def test_trailers_are_listed_from_the_newest(fleet):
    await fleet.send(
        record("1-2", ts="2026-12-20T12:00:00Z"),
        record("1-3", ts="2026-12-20T13:00:00Z", rec_type="trailer_changed", trailer="TL_099"),
    )
    new, old = (await fleet.get(f"/api/vehicles/{CAB}"))["hitch_history"]
    assert new == {
        "id": 2,
        "tractor": "TR_001",
        "trailer": "TL_099",
        "from_utc": "2026-12-20T13:00:00Z",
        "to_utc": None,
    }
    assert (old["trailer"], old["to_utc"]) == ("TL_042", "2026-12-20T13:00:00Z")


async def test_long_history_covers_the_whole_period_and_keeps_the_peak(fleet):
    records = [record(f"9-{n + 2}", ts=ago(240 - n), hot_temp=118.0 if n == 77 else 50.0) for n in range(240)]
    for start in range(0, 240, 60):
        await fleet.send(*records[start : start + 60])

    history = (await fleet.get(f"/api/vehicles/{CAB}?hours=24&limit=30"))["history"]
    times = [point["ts_utc"] for point in history]
    assert 28 <= len(history) <= 30
    assert times == sorted(times)
    # Of equally hot records the first one is taken, so the points do not jump when the page is refreshed.
    assert (history[0]["rec_id"], history[-1]["rec_id"]) == ("9-2", "9-241")
    assert [point["rec_id"] for point in history if point["max_temp_c"] == 118.0] == ["9-79"]
    steps = [datetime.fromisoformat(b) - datetime.fromisoformat(a) for a, b in pairwise(times)]
    assert max(steps) < timedelta(minutes=18)  # two slots of 240 / 29 minutes: no hole in the chart

    last_hour = (await fleet.get(f"/api/vehicles/{CAB}?hours=1&limit=60"))["history"]
    assert [point["rec_id"] for point in last_hour] == [f"9-{n + 2}" for n in range(180, 240)]


async def test_alarm_stays_in_a_long_history_among_hotter_records(fleet):
    records = [record(f"9-{n + 2}", ts=ago(60 - n), hot_temp=90.0) for n in range(60)]
    records[31] = alarm("9-33", ts=ago(29), sev=2, reason="ML_BEARING_IMPULSE", hot_temp=48.0)
    await fleet.send(*records)
    history = (await fleet.get(f"/api/vehicles/{CAB}?limit=5"))["history"]
    assert "9-33" in [point["rec_id"] for point in history]


@pytest.mark.parametrize("count", [1, 2, 5, 6, 64])
@pytest.mark.parametrize("limit", [1, 2, 5])
async def test_history_never_has_more_points_than_asked(fleet, count, limit):
    await fleet.send(*(record(f"9-{n + 2}", ts=ago(count - n)) for n in range(count)))
    async with fleet.sessions() as session:
        history = (await views.get_vehicle(session, CAB, hours=0, limit=limit))["history"]
    ids = [point["rec_id"] for point in history]
    if count <= limit:
        assert ids == [f"9-{n + 2}" for n in range(count)]
    else:
        assert max(1, limit - 1) <= len(set(ids)) == len(ids) <= limit
        assert ids[-1] == f"9-{count + 1}"  # the newest measurement is always on the chart


async def test_period_without_records_is_empty(fleet):
    await fleet.send(alarm("1-2", ts=ago(300)))
    detail = await fleet.get(f"/api/vehicles/{CAB}?hours=1")
    assert detail["history"] == []
    # The state, the alarms and the trailers do not depend on the period.
    assert detail["vehicle"]["status_code"] == "red"
    assert (len(detail["alerts"]), len(detail["hitch_history"])) == (1, 1)


async def test_history_is_in_order_of_measuring_and_without_foreign_trailers(fleet):
    await fleet.send(record("1-5", ts=ago(5)), alarm("1-6", ts=ago(4), unbound=True, trailer="TL_999"))
    await fleet.send(record("1-2", ts=ago(9)))
    history = (await fleet.get(f"/api/vehicles/{CAB}"))["history"]
    assert [point["rec_id"] for point in history] == ["1-2", "1-5"]


async def test_foreign_alarm_shows_no_temperatures_of_the_truck_that_heard_it(fleet):
    await fleet.send(alarm("1-2", unbound=True, trailer="TL_999"))
    [item] = await fleet.alerts()
    assert (item["unbound"], item["trailer"], item["wheel_c"], item["pair_c"]) == (True, "TL_999", None, None)


async def test_broken_sensor_is_named_and_has_no_temperature(fleet):
    # The cab raises no alarm for it: the record names no wheel, only marks one as open.
    broken = record(wheel="OK")
    broken["wheels"][3].update(c=0.0, sev=2, open=True)
    await fleet.send(broken)

    truck = await fleet.truck()
    assert (truck["status_code"], truck["hottest_wheel"]) == ("yellow", "P3-R")
    assert (truck["reason"], truck["reason_uk"]) == (
        "SENSOR_WEAK_SIGNAL",
        "Датчик не чути. Перевірте кабель",
    )
    assert (truck["max_temp_c"], truck["max_delta_c"]) == (44.5, 0.5)  # 0.0 of the broken one does not count
    assert [(w["c"], w["open"]) for w in truck["wheels"] if w["w"] == "P3-R"] == [(None, True)]
    [item] = await fleet.alerts()
    assert (item["wheel"], item["reason"]) == ("P3-R", "SENSOR_WEAK_SIGNAL")
    assert (item["wheel_c"], item["pair_c"]) == (None, 44.5)


async def test_note_about_a_reported_sensor_stays_in_the_server(fleet):
    """It keeps in mind which broken sensors are in the journal, also while their module is silent."""
    broken = record("1-2")
    broken["wheels"][3].update(c=0.0, sev=2, open=True)
    for n, heard in ((2, 4), (3, 4), (4, 2)):
        await fleet.send(broken | {"id": f"1-{n}", "wheels": broken["wheels"][:heard]})
        fields = [wheel.keys() for wheel in (await fleet.truck())["wheels"]]
        assert fields == [{"w", "c", "vib", "sev", "open", "silent"}] * heard


async def test_silent_knock_sensor_is_marked_and_is_no_alarm(fleet):
    item = record("1-2")
    item["wheels"][3]["silent"] = True
    await fleet.send(item)
    detail = await fleet.get(f"/api/vehicles/{CAB}")
    [point] = detail["history"]
    for wheels in (detail["vehicle"]["wheels"], point["wheels"]):
        assert [(wheel["w"], wheel["silent"]) for wheel in wheels][2:] == [("P3-L", False), ("P3-R", True)]
    truck = detail["vehicle"]
    assert (truck["status_code"], truck["hottest_wheel"], truck["reason"]) == ("ok", "P3-L", "NORMAL")
    assert await fleet.alerts() == []


async def test_alarm_shows_the_temperatures_of_its_own_axle(fleet):
    # The bearing of a cool wheel knocks while another wheel of the truck is warmer.
    knock = record(rec_type="alarm", wheel="T1-L", reason="ML_BEARING_IMPULSE", hot_temp=58.0)
    knock["wheels"][0]["sev"] = 2
    await fleet.send(knock)
    for path in ("/api/alerts", "/api/alerts?unreviewed=1", f"/api/vehicles/{CAB}"):
        [item] = (await fleet.get(path))["alerts"]
        assert (item["max_temp_c"], item["wheel_c"], item["pair_c"]) == (58.0, 41.0, 41.5), path


async def test_driver_phone_is_shown_with_the_truck_and_nowhere_else(fleet):
    changed = await fleet.client.patch(f"/api/devices/{CAB}", json={"driver_phone": "067 123-45-67"})
    assert changed.json()["device"]["driver_phone"] == PHONE
    await fleet.send(alarm("1-2"))

    shown = await fleet.get("/api/fleet")
    assert shown["vehicles"][0]["driver_phone"] == PHONE
    assert (await fleet.get(f"/api/vehicles/{CAB}"))["vehicle"]["driver_phone"] == PHONE
    assert (await fleet.get("/api/devices"))["devices"][0]["driver_phone"] == PHONE

    assert len(shown["telegram_recent"]) == 1
    texts = {"telegram": json.dumps(shown["telegram_recent"])}
    for path in (
        "/api/alerts",
        "/api/export/ml?format=csv&labeled_only=0",
        "/api/export/ml?format=jsonl&labeled_only=0",
    ):
        response = await fleet.client.get(path)
        assert response.status_code == 200 and "TR_001" in response.text
        texts[path] = response.text
    for where, text in texts.items():
        assert PHONE[4:] not in text, where


async def test_deleted_truck_leaves_the_fleet_but_not_the_journal(fleet):
    await fleet.client.patch(f"/api/devices/{CAB}", json={"driver_phone": PHONE})
    await fleet.send(alarm("1-2"))
    assert (await fleet.client.delete(f"/api/devices/{CAB}")).status_code == 200

    assert (await fleet.get("/api/fleet"))["vehicles"] == []
    assert (await fleet.get("/api/devices"))["devices"] == []
    assert [item["rec_id"] for item in await fleet.alerts()] == ["1-2"]
    detail = await fleet.get(f"/api/vehicles/{CAB}")
    assert len(detail["history"]) == 1
    assert detail["vehicle"]["driver_phone"] == ""
