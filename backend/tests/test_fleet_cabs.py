"""The registry of cabs, the erasing of places and the answers of mechanics."""

import asyncio
import json
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import select

from app.fleet import service
from app.fleet.models import CabRecord
from app.fleet.packets import validate_ingest_batch
from app.models import Base
from app.panel import create_app
from tests.fleet_tools import CAB, LOGIN, alarm, record

OTHER = "CAB_OTHER1"
LAT, LON = 49.8412, 23.8124  # the place in every record()
PHONE = "+380671234567"


@pytest.fixture
def settings(settings):
    """Without the daily cleaning: at the start of the server it could meet the first records of a test."""
    settings.place_days = 0
    return settings


def ago(**time: float) -> datetime:
    return datetime.now(UTC) - timedelta(**time)


async def knock(fleet, rec_id: str, key: str, dev_id: str = CAB) -> int:
    """The status that a cab with this key gets for a new record."""
    response = await fleet.post({"v": 1, "dev": dev_id, "fw": "3.0.0", "recs": [record(rec_id)]}, key)
    return response.status_code


async def change(fleet, dev_id: str = CAB, **fields) -> dict:
    response = await fleet.client.patch(f"/api/devices/{dev_id}", json=fields)
    assert response.status_code == 200, response.text
    return response.json()["device"]


async def listed(fleet) -> dict[str, dict]:
    return {cab["dev_id"]: cab for cab in (await fleet.get("/api/devices"))["devices"]}


async def places(fleet, dev_id: str = CAB) -> list[float | None]:
    """Latitudes in the history of a truck, the oldest first."""
    return [point["lat"] for point in (await fleet.get(f"/api/vehicles/{dev_id}"))["history"]]


async def export(fleet, fmt: str = "jsonl") -> str:
    response = await fleet.client.get(f"/api/export/ml?format={fmt}&labeled_only=0")
    assert response.status_code == 200, response.text
    return response.text


async def panel(fleet, dev_id: str = CAB) -> dict[str, str]:
    """Everything that the panel can load, as text."""
    pages = ("/api/fleet", "/api/devices", "/api/alerts", f"/api/vehicles/{dev_id}", "/api/ota/releases")
    texts = {page: json.dumps(await fleet.get(page)) for page in pages}
    return texts | {fmt: await export(fleet, fmt) for fmt in ("csv", "jsonl")}


async def stored(fleet) -> str:
    """All rows of the database."""
    async with fleet.sessions() as session:
        tables = [await session.execute(select(table)) for table in Base.metadata.sorted_tables]
        return "\n".join(str(row) for rows in tables for row in rows)


async def erase_old(fleet, days: int = 365) -> int:
    async with fleet.sessions() as session:
        erased = await service.erase_old_places(session, days)
        await session.commit()
    return erased


# Registry


async def test_added_cab_gets_a_key_and_can_send_at_once(fleet):
    new = {"dev_id": "CAB_NEW01", "fleet_name": "Київ-Карго", "label": "Volvo FH"}
    response = await fleet.client.post("/api/devices", json=new)
    assert response.status_code == 201, response.text
    cab, key = response.json()["device"], response.json()["device_key"]
    assert new.items() <= cab.items()
    assert len(key) == 32 and cab["key_hint"] == key[-4:] and cab["enabled"] is True
    assert await knock(fleet, "n-1", key, "CAB_NEW01") == 200
    assert (await listed(fleet))["CAB_NEW01"]["total_records"] == 1


async def test_cab_without_a_fleet_gets_the_common_name(fleet):
    response = await fleet.client.post("/api/devices", json={"dev_id": "CAB_NEW01"})
    assert response.json()["device"]["fleet_name"] == "Автопарк"


async def test_same_id_again_is_refused_and_changes_nothing(fleet):
    response = await fleet.client.post("/api/devices", json={"dev_id": CAB, "label": "MAN"})
    assert (response.status_code, response.json()) == (400, {"error": f"Device '{CAB}' already exists"})
    assert (await listed(fleet))[CAB]["label"] == "DAF XF"
    assert await knock(fleet, "1-2", fleet.keys[CAB]) == 200


@pytest.mark.parametrize("dev_id", ["", "AB", "A" * 25, "CAB 1", "CAB/1", "КАБ_1"])
async def test_wrong_id_is_refused(fleet, dev_id):
    response = await fleet.client.post("/api/devices", json={"dev_id": dev_id})
    assert response.status_code == 400 and response.json()["error"].startswith("Invalid dev_id")
    assert list(await listed(fleet)) == [CAB]


async def test_change_touches_only_the_fields_that_were_sent(fleet):
    before = await change(fleet, driver_phone=PHONE)
    after = await change(fleet, label="DAF XF 105")
    assert after == before | {"label": "DAF XF 105", "updated_utc": after["updated_utc"]}
    assert (await change(fleet, fleet_name=" "))["fleet_name"] == "Львів-Транс"  # a truck always has a fleet
    assert (await change(fleet, label=""))["label"] == ""


async def test_new_name_is_shown_with_the_truck(fleet):
    await fleet.send(record("1-2"))
    await change(fleet, fleet_name="Київ-Карго", label="MAN TGX")
    truck = await fleet.truck()
    assert (truck["fleet_name"], truck["label"]) == ("Київ-Карго", "MAN TGX")


async def test_disabled_cab_is_refused_until_it_is_enabled(fleet):
    key = fleet.keys[CAB]
    assert (await change(fleet, enabled=False))["enabled"] is False
    assert await knock(fleet, "1-2", key) == 401
    assert (await listed(fleet))[CAB]["enabled"] is False  # still in the list, or nobody could enable it
    await change(fleet, enabled=True)
    assert await knock(fleet, "1-2", key) == 200


async def test_rotated_key_replaces_the_old_one_and_enables_the_cab(fleet):
    await change(fleet, enabled=False)
    response = await fleet.client.post(f"/api/devices/{CAB}/rotate-key")
    assert response.status_code == 200, response.text
    cab, key = response.json()["device"], response.json()["device_key"]
    assert len(key) == 32 and cab["key_hint"] == key[-4:] and cab["enabled"] is True
    assert await knock(fleet, "1-2", fleet.keys[CAB]) == 401
    assert await knock(fleet, "1-2", key) == 200


async def test_deleted_cab_stays_deleted_until_it_is_added_again(fleet):
    old_key, device = fleet.keys[CAB], f"/api/devices/{CAB}"
    await fleet.send(record("1-2"))
    assert (await fleet.client.delete(device)).json() == {"ok": True, "dev_id": CAB}

    assert await knock(fleet, "1-3", old_key) == 401
    assert await listed(fleet) == {}
    for answer in (
        await fleet.client.delete(device),
        await fleet.client.patch(device, json={"enabled": True}),
        await fleet.client.post(f"{device}/rotate-key"),
    ):
        assert (answer.status_code, answer.json()) == (404, {"error": "device_not_found"})

    response = await fleet.client.post("/api/devices", json={"dev_id": CAB, "label": "MAN TGX"})
    assert response.status_code == 201, response.text
    assert response.json()["device"]["label"] == "MAN TGX"
    assert await knock(fleet, "1-3", old_key) == 401
    assert await knock(fleet, "1-3", response.json()["device_key"]) == 200
    assert await places(fleet) == [LAT, LAT]  # the history from before goes on


async def test_deleted_truck_leaves_the_fleet_but_not_the_journal(fleet):
    await fleet.send(alarm("1-2"))
    await fleet.client.delete(f"/api/devices/{CAB}")
    assert (await fleet.get("/api/fleet"))["vehicles"] == []
    assert [item["rec_id"] for item in await fleet.alerts()] == ["1-2"]
    assert await places(fleet) == [LAT]


@pytest.mark.parametrize("dev_id", ["CAB_NEW01", CAB])
async def test_two_requests_at_once_add_one_cab(fleet, dev_id):
    """Also for a cab that was deleted before: its row is already in the table."""
    await fleet.client.delete(f"/api/devices/{CAB}")
    async with fleet.sessions() as session:
        await service.add_cab(session, dev_id, "", "", "")  # holds the row until both requests get to it
        new = {"dev_id": dev_id}
        requests = [asyncio.create_task(fleet.client.post("/api/devices", json=new)) for _ in range(2)]
        await asyncio.sleep(0.2)
        await session.rollback()
    added, refused = sorted(await asyncio.gather(*requests), key=lambda answer: answer.status_code)
    assert (added.status_code, refused.status_code) == (201, 400)
    assert refused.json() == {"error": f"Device '{dev_id}' already exists"}
    assert await knock(fleet, "1-2", added.json()["device_key"], dev_id) == 200


async def test_key_is_shown_once_and_kept_nowhere(fleet, caplog):
    device = "/api/devices/CAB_NEW01"
    added = await fleet.client.post("/api/devices", json={"dev_id": "CAB_NEW01"})
    rotated = await fleet.client.post(f"{device}/rotate-key")
    keys = [answer.json()["device_key"] for answer in (added, rotated)]
    fleet.keys["CAB_NEW01"] = keys[1]
    reply = await fleet.send(alarm("1-2"), dev_id="CAB_NEW01")

    texts = await panel(fleet, "CAB_NEW01") | {"cab": json.dumps(reply), "database": await stored(fleet)}
    texts["change"] = json.dumps(await change(fleet, "CAB_NEW01", label="MAN"))
    texts["again"] = (await fleet.client.post("/api/devices", json={"dev_id": "CAB_NEW01"})).text
    texts["erase"] = (await fleet.client.post(f"{device}/erase-locations")).text
    texts["delete"] = (await fleet.client.delete(device)).text
    texts["log"] = caplog.text
    assert [name for name, text in texts.items() for key in keys if key in text] == []


# Phone of the driver


@pytest.mark.parametrize(
    ("typed", "phone"),
    [
        ("067 123-45-67", PHONE),
        ("(067) 123 45 67", PHONE),
        ("8 067 123 45 67", PHONE),
        ("380671234567", PHONE),
        ("00380671234567", PHONE),
        ("+38 (067) 123\u201345\u201367", PHONE),
        ("+48 600 100 200", "+48600100200"),
        ("000 000 00 01", "+380000000001"),
        ("  ", ""),
    ],
)
async def test_phone_is_understood_however_it_is_written(fleet, typed, phone):
    assert (await change(fleet, driver_phone=typed))["driver_phone"] == phone
    response = await fleet.client.post("/api/devices", json={"dev_id": "CAB_NEW01", "driver_phone": typed})
    assert (response.status_code, response.json()["device"]["driver_phone"]) == (201, phone)


@pytest.mark.parametrize(
    "typed", ["+38067123456", "+3806712345678", "671234567", "067 123 45 67 Іван", "+123", "+"]
)
async def test_wrong_phone_is_refused_and_changes_nothing(fleet, typed):
    await change(fleet, driver_phone=PHONE)
    fields = {"label": "MAN", "driver_phone": typed}
    changed = await fleet.client.patch(f"/api/devices/{CAB}", json=fields)
    added = await fleet.client.post("/api/devices", json=fields | {"dev_id": "CAB_NEW01"})
    for answer in (changed, added):
        assert (answer.status_code, answer.json()) == (400, {"error": "invalid_phone"})
    cabs = await listed(fleet)
    assert list(cabs) == [CAB]
    assert (cabs[CAB]["label"], cabs[CAB]["driver_phone"]) == ("DAF XF", PHONE)


async def test_phone_is_shown_only_with_the_truck_and_leaves_together_with_it(fleet):
    await change(fleet, driver_phone=PHONE)
    await fleet.send(alarm("1-2"))
    detail = await fleet.get(f"/api/vehicles/{CAB}")
    overview = await fleet.get("/api/fleet")
    assert detail["vehicle"]["driver_phone"] == overview["vehicles"][0]["driver_phone"] == PHONE
    assert len(overview["telegram_recent"]) == 1
    elsewhere = [overview["telegram_recent"], detail["alerts"], detail["history"], await fleet.alerts()]
    elsewhere += [await export(fleet, "csv"), await export(fleet)]
    assert PHONE[4:] not in json.dumps(elsewhere)

    await fleet.client.delete(f"/api/devices/{CAB}")
    assert (await fleet.get(f"/api/vehicles/{CAB}"))["vehicle"]["driver_phone"] == ""
    assert PHONE[4:] not in await stored(fleet)


# Places


async def test_places_of_one_truck_are_erased_everywhere(fleet):
    await fleet.add(OTHER)
    await fleet.send(record("a-1", ts=ago(minutes=4)), alarm("a-2", ts=ago(minutes=3)))
    await fleet.send(alarm("a-3", ts=ago(minutes=5), unbound=True))
    await fleet.send(alarm("b-1", ts=ago(minutes=2)), dev_id=OTHER)

    response = await fleet.client.post(f"/api/devices/{CAB}/erase-locations")
    assert (response.status_code, response.json()) == (200, {"ok": True, "dev_id": CAB, "erased": 3})

    own, other = await fleet.truck(), await fleet.truck(OTHER)
    assert (own["lat"], own["lon"], other["lat"], other["lon"]) == (None, None, LAT, LON)
    assert (await places(fleet), await places(fleet, OTHER)) == ([None, None], [LAT])
    exported = [json.loads(line) for line in (await export(fleet)).splitlines()]
    for rows in (await fleet.alerts(), exported):
        assert {row["rec_id"]: (row["lat"], row["lon"]) for row in rows} == {
            "a-2": (None, None),
            "a-3": (None, None),
            "b-1": (LAT, LON),
        }
    # Everything else about the truck stays.
    assert (own["severity"], own["max_temp_c"], own["total_records"]) == (3, 118.0, 3)


async def test_erased_place_is_left_nowhere(fleet):
    await fleet.send(record("1-2"), alarm("1-3", ts="2026-12-20T12:05:00Z"))
    assert str(LAT) in await stored(fleet)
    await fleet.client.post(f"/api/devices/{CAB}/erase-locations")
    texts = await panel(fleet) | {"database": await stored(fleet)}
    assert [name for name, text in texts.items() if str(LAT) in text or str(LON) in text] == []


async def test_raw_record_is_kept_without_the_place(fleet):
    sent = record("1-2", note="як надіслав екран")
    await fleet.send(sent)
    async with fleet.sessions() as session:
        saved = await session.scalar(select(CabRecord))
    assert (saved.lat, saved.lon) == (LAT, LON)
    assert saved.raw == {name: value for name, value in sent.items() if name not in ("lat", "lon")}


async def test_records_sent_later_do_not_bring_places_back(fleet):
    await fleet.send(record("a-1", ts=ago(hours=2)))
    await fleet.client.post(f"/api/devices/{CAB}/erase-locations")
    await fleet.send(alarm("a-2", ts=ago(hours=1)))  # was waiting in the queue of the cab
    assert (await fleet.truck())["lat"] is None
    assert [item["lat"] for item in await fleet.alerts()] == [None]
    await fleet.send(record("a-3", ts=ago(seconds=-60)))
    assert await places(fleet) == [None, None, LAT]
    assert (await fleet.truck())["lat"] == LAT


async def test_batch_that_waited_for_the_erasing_loses_its_places_too(fleet):
    async with fleet.sessions() as session:
        await service.erase_places(session, CAB)
        batch = asyncio.create_task(fleet.send(record("a-1", ts=ago(minutes=1))))
        await asyncio.sleep(0.2)  # the batch gets to the locked row of the cab
        assert not batch.done()
        await session.commit()
    assert (await batch)["ack"] == ["a-1"]
    assert await places(fleet) == [None]


async def test_unknown_cab_is_refused_and_a_deleted_one_can_still_be_erased(fleet):
    unknown = await fleet.client.post("/api/devices/CAB_NOBODY/erase-locations")
    assert (unknown.status_code, unknown.json()) == (404, {"error": "device_not_found"})

    await fleet.send(record("1-2", ts=ago(minutes=2)))
    await fleet.client.delete(f"/api/devices/{CAB}")
    assert (await fleet.client.post(f"/api/devices/{CAB}/erase-locations")).json()["erased"] == 1
    assert await places(fleet) == [None]
    await fleet.add()  # the same truck again: its queue still holds a record from before
    await fleet.send(record("1-3", ts=ago(minutes=1)))
    assert await places(fleet) == [None, None]


async def test_old_places_are_erased_after_the_period_and_not_before(fleet):
    await fleet.add(OTHER)
    await fleet.send(alarm("old", ts=ago(days=366)), alarm("new", ts=ago(days=364)))
    await fleet.send(record("b-1", ts=ago(days=366)), dev_id=OTHER)

    assert await erase_old(fleet) == 2
    assert await places(fleet) == [None, LAT]
    assert {item["rec_id"]: item["lat"] for item in await fleet.alerts()} == {"old": None, "new": LAT}
    assert ((await fleet.truck())["lat"], (await fleet.truck(OTHER))["lat"]) == (LAT, None)
    assert await erase_old(fleet) == 0


async def test_old_live_place_is_erased_although_the_truck_still_reports(fleet):
    """Without GNSS the cab sends no place, so the live one stays from an older record."""
    await fleet.send(record("old", ts=ago(days=366)))
    await fleet.send(record("new", ts=ago(minutes=1), lat=0.0, lon=0.0))
    assert (await fleet.truck())["lat"] == LAT
    assert await erase_old(fleet) == 1
    truck = await fleet.truck()
    assert (truck["lat"], truck["lon"]) == (None, None)


async def test_cleaning_starts_with_the_server(fleet):
    await fleet.send(record("old", ts=ago(days=3)))
    server = create_app(fleet.settings.model_copy(update={"place_days": 2}))
    async with server.router.lifespan_context(server):
        for _ in range(100):
            if await places(fleet) == [None]:
                break
            await asyncio.sleep(0.02)
    assert await places(fleet) == [None]


# Answers of mechanics


async def answer(fleet, alert_id: int, **body):
    return await fleet.client.post(f"/api/alerts/{alert_id}/label", json=body)


@pytest.mark.parametrize(
    ("label", "words"),
    [
        ("brake_caliper", "Підтверджено: супорт / гальмо"),
        ("bearing", "Підтверджено: підшипник"),
        ("sensor_cable", "Датчик або кабель"),
        ("false_alarm", "Хибна тривога"),
    ],
)
async def test_answer_of_a_mechanic_is_kept_with_the_alarm(fleet, label, words):
    await fleet.send(alarm("1-2"))
    [item] = await fleet.alerts()
    # The name comes from the login, a page cannot sign for somebody else.
    response = await answer(fleet, item["id"], label=label, note=" люфт є ", actor="web:taras")
    assert response.status_code == 200, response.text
    [saved] = await fleet.alerts()
    assert response.json() == {"ok": True, "alert": saved}
    assert saved["mechanic_label"] == label
    assert (saved["mechanic_note"], saved["labeled_by"]) == ("люфт є", f"web:{LOGIN}")
    assert saved["labeled_utc"]


async def test_answered_alarm_stops_waiting_until_the_answer_is_taken_back(fleet):
    await fleet.send(alarm("1-2"), alarm("1-3", ts="2026-12-20T12:05:00Z", wheel="P2-L"))
    first = (await fleet.alerts())[-1]["id"]

    async def waiting() -> tuple[list[str], int, int]:
        rows = (await fleet.get("/api/alerts?unreviewed=1"))["alerts"]
        overview = await fleet.get("/api/fleet")
        return [row["rec_id"] for row in rows], overview["unreviewed_alerts"], overview["labeled_alerts"]

    assert await waiting() == (["1-3", "1-2"], 2, 0)
    await answer(fleet, first, label="bearing", note="люфт")
    assert await waiting() == (["1-3"], 1, 1)
    taken_back = (await answer(fleet, first, label="unreviewed")).json()["alert"]
    assert (taken_back["mechanic_label"], taken_back["mechanic_note"]) == ("unreviewed", "")
    assert await waiting() == (["1-3", "1-2"], 2, 0)


async def test_one_answer_is_for_the_whole_breakdown(fleet):
    """A warning, a red alarm and "drove on" are one hot wheel, and the mechanic looks at it once."""

    def at(hour: int, minute: int = 0) -> str:
        return f"2026-12-20T{hour:02}:{minute:02}:00Z"

    await fleet.add("CAB_OTHER")
    await fleet.send(
        alarm("1-1", ts="2026-12-19T20:00:00Z"),  # more than 12 hours before
        alarm("1-2", ts=at(12), sev=2, reason="TEMP_DELTA_HIGH"),
        alarm("1-3", ts=at(12, 5)),
        alarm("1-4", ts=at(12, 9), rec_type="moving_with_red"),
        alarm("1-5", ts=at(12, 6), wheel="P2-L"),
        alarm("1-6", ts=at(12, 7), trailer="TL_777"),
        alarm("1-7", ts=at(12, 8), reason="SENSOR_WEAK_SIGNAL", sev=2),
        alarm("1-8", ts=at(23, 50)),  # less than 12 hours after the previous one
    )
    await fleet.send(alarm("1-3", ts=at(12, 5)), dev_id="CAB_OTHER")
    numbers = {(a["dev_id"], a["rec_id"]): a["id"] for a in await fleet.alerts()}

    async def answered() -> set[tuple[str, str]]:
        return {(a["dev_id"], a["rec_id"]) for a in await fleet.alerts() if a["mechanic_label"] == "bearing"}

    one = {(CAB, f"1-{n}") for n in (2, 3, 4, 8)}
    for asked in ("1-2", "1-4", "1-8"):
        await answer(fleet, numbers[CAB, asked], label="bearing")
        assert await answered() == one, asked
        await answer(fleet, numbers[CAB, "1-3"], label="unreviewed")
        assert await answered() == set(), asked


async def test_two_answers_at_once_do_not_mix(fleet):
    await fleet.send(*[alarm(f"1-{n}", ts=f"2026-12-20T12:0{n}:00Z") for n in range(1, 9)])
    ids = [item["id"] for item in await fleet.alerts()]
    labels = ("bearing", "brake_caliper")
    for _ in range(5):
        done = await asyncio.gather(*[answer(fleet, i, label=labels[i % 2]) for i in ids])
        assert {response.status_code for response in done} == {200}
        assert len({item["mechanic_label"] for item in await fleet.alerts()}) == 1


async def test_unknown_label_is_refused_and_the_answer_stays(fleet):
    await fleet.send(alarm("1-2"))
    [item] = await fleet.alerts()
    await answer(fleet, item["id"], label="bearing", note="люфт")
    before = await fleet.alerts()
    for label in ("bogus", "", "Bearing"):
        response = await answer(fleet, item["id"], label=label)
        assert response.status_code == 400 and "Unsupported mechanic label" in response.json()["error"]
    assert (await answer(fleet, item["id"], note="без відповіді")).status_code == 422
    assert await fleet.alerts() == before


async def test_label_for_an_unknown_alarm_is_refused(fleet):
    response = await answer(fleet, 12345, label="bearing")
    assert (response.status_code, response.json()) == (404, {"error": "alert_not_found"})
    assert (await answer(fleet, 2**63, label="bearing")).status_code == 422  # the database cannot hold it


async def test_long_note_is_cut_to_what_the_database_holds(fleet):
    await fleet.send(alarm("1-2"))
    [item] = await fleet.alerts()
    response = await answer(fleet, item["id"], label="bearing", note="ї" * 500)
    assert response.json()["alert"]["mechanic_note"] == "ї" * 240


async def test_batch_that_waited_while_the_cab_was_disabled_is_refused(fleet):
    batch = validate_ingest_batch({"v": 1, "dev": CAB, "recs": [alarm("1-2")]})
    async with fleet.sessions() as session:
        cab = await service.authenticate(session, CAB, fleet.keys[CAB])
        await session.commit()
        await fleet.client.patch(f"/api/devices/{CAB}", json={"enabled": False})
        with pytest.raises(service.FleetError, match="invalid_device_key"):
            await service.take_batch(session, cab, batch, telegram=False)
    assert await fleet.alerts() == []
