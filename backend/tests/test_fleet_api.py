"""The API of the panel compared with what its pages (app/fleet/web) and the screens in cabs need."""

import asyncio
import re
import time
from datetime import UTC, datetime, timedelta

import pytest

from app.fleet import router
from app.fleet.http import WEB_DIR
from tests.fleet_tools import CAB, alarm, record

REFUSED = (401, {"error": "invalid_device_key"})
MORNING = "2026-12-20T08:00:00Z"


def batch(*records, dev_id=CAB):
    return {"v": 1, "dev": dev_id, "fw": "3.0.0", "recs": list(records)}


def answer_of(response):
    return response.status_code, response.json()


def read_by_pages(name: str, *pages: str) -> set[str]:
    """Fields that the pages take from what they call `name`. In h("a.btn") it is a tag, not a name."""
    code = "".join((WEB_DIR / f"{page}.js").read_text() for page in pages)
    return set(re.findall(rf'(?<![\w."]){name}\.(\w+)', code))


# Cabs


@pytest.mark.parametrize("path", ["/api/ingest", "/api/v1/ingest"])
@pytest.mark.parametrize(
    ("header", "value"),
    [("X-Device-Key", "{}"), ("Authorization", "Bearer {}"), ("Authorization", "bearer {}")],
)
async def test_cab_is_let_in_by_its_key(fleet, path, header, value):
    headers = {header: value.format(fleet.keys[CAB])}
    response = await fleet.stranger.post(path, json=batch(record("1-1")), headers=headers)
    assert answer_of(response) == (200, {"ack": ["1-1"], "cfg": 1, "fw": None})


async def test_every_refused_cab_gets_the_same_answer(fleet):
    other, off, deleted = "CAB_000001", "CAB_000002", "CAB_000003"
    for dev_id in (other, off, deleted):
        await fleet.add(dev_id)
    await fleet.client.patch(f"/api/devices/{off}", json={"enabled": False})
    await fleet.client.delete(f"/api/devices/{deleted}")

    own = batch(record())
    assert answer_of(await fleet.stranger.post("/api/ingest", json=own)) == REFUSED
    assert answer_of(await fleet.client.post("/api/ingest", json=own)) == REFUSED  # a login is not a key
    for key in ("", "wrong", "\xe9", fleet.keys[other]):
        assert answer_of(await fleet.post(own, key.encode("latin-1"))) == REFUSED
    for dev_id in (off, deleted, "CAB_FFFFFF"):
        body = batch(record(), dev_id=dev_id)
        assert answer_of(await fleet.post(body, fleet.keys.get(dev_id, "any"))) == REFUSED
    assert (await fleet.get("/api/fleet"))["vehicles"] == []


@pytest.mark.parametrize(
    "body",
    [b"", b"not json", b"\xff\xfe\xfd", b'{"v":1', b"[" * 60_000, b'{"v":' + b"9" * 5000 + b"}"],
    ids=["empty", "text", "bytes", "cut", "nested", "digits"],
)
async def test_unreadable_body_is_refused(fleet, body):
    assert answer_of(await fleet.post(body)) == (400, {"error": "invalid_json"})


@pytest.mark.parametrize("body", [[], None, {}, {"v": 2, "dev": CAB, "recs": [record()]}])
async def test_json_that_is_not_a_batch_is_refused(fleet, body):
    status, answer = answer_of(await fleet.post(body))
    assert status == 400 and answer["error"]


# Fault modes


async def set_mode(fleet, mode):
    done = await fleet.client.post("/api/admin/fault-mode", json={"mode": mode})
    assert answer_of(done) == (200, {"ok": True, "fault_mode": mode})
    assert (await fleet.get("/api/fleet"))["fault_mode"] == mode


async def test_fault_mode_ends_by_itself(fleet, monkeypatch):
    """A forgotten one would leave the whole fleet without alarms."""
    await set_mode(fleet, "http_500")
    until = (await fleet.get("/api/fleet"))["fault_until"] / 1000
    assert 590 < until - time.time() <= 600
    assert (await fleet.post(batch(record("1-1")))).status_code == 500
    fleet.app.state.fault = ("http_500", time.time() - 1)
    assert (await fleet.get("/api/fleet"))["fault_mode"] == "normal"
    assert (await fleet.post(batch(record("1-1")))).status_code == 200


async def test_fault_mode_is_changed_only_by_a_dispatcher(fleet):
    refused = await fleet.stranger.post("/api/admin/fault-mode", json={"mode": "http_500"})
    assert answer_of(refused) == (401, {"error": "authentication_required"})
    unknown = await fleet.client.post("/api/admin/fault-mode", json={"mode": "burn"})
    assert unknown.status_code == 422 and unknown.json()["error"]
    assert (await fleet.get("/api/fleet"))["fault_mode"] == "normal"


@pytest.mark.parametrize(("mode", "status"), [("http_500", 500), ("silent", 503)])
async def test_faulty_server_stores_nothing(fleet, monkeypatch, mode, status):
    assert router.SILENCE > 12  # so long the cab waits for an answer (ModemTask.cpp, AT+HTTPACTION)
    monkeypatch.setattr(router, "SILENCE", 0)
    await set_mode(fleet, mode)
    assert (await fleet.post(batch(alarm("1-1")))).status_code == status
    assert (await fleet.get("/api/fleet"))["vehicles"] == []

    await set_mode(fleet, "normal")
    assert (await fleet.send(alarm("1-1")))["ack"] == ["1-1"]
    assert len(await fleet.alerts()) == 1


async def test_lost_ack_makes_the_cab_repeat_a_record_that_is_stored(fleet):
    await set_mode(fleet, "drop_ack")
    assert await fleet.send(alarm("1-1")) == {"ack": [], "cfg": 1, "fw": None}
    assert (await fleet.truck())["severity"] == 3

    await set_mode(fleet, "normal")
    assert (await fleet.send(alarm("1-1")))["ack"] == ["1-1"]
    assert (await fleet.truck())["total_records"] == 1
    assert len(await fleet.alerts()) == 1


# Pages


async def test_first_page_gets_every_field_it_reads(fleet):
    await fleet.send(alarm("1-1"))
    page = await fleet.get("/api/fleet")
    truck, wheel, message = page["vehicles"][0], page["vehicles"][0]["wheels"][0], page["telegram_recent"][0]

    of_page, of_truck = (
        read_by_pages("f", "engineer"),
        read_by_pages("v", "app", "engineer", "fleet_map", "rig", "screens", "words"),
    )
    of_wheel, of_message = (
        read_by_pages("w(?:heel)?", "rig", "screens", "words"),
        read_by_pages("m", "engineer"),
    )
    assert {"telegram_recent", "fault_mode"} <= of_page and {"status_code", "age_sec"} <= of_truck
    assert {"c", "vib", "sev"} <= of_wheel and {"text", "status"} <= of_message

    assert of_page <= page.keys()
    assert of_truck <= truck.keys()
    assert of_wheel <= wheel.keys()
    assert of_message <= message.keys()


async def test_page_of_a_truck_gets_every_field_it_reads(fleet):
    await fleet.send(record("1-1", ts=MORNING), alarm("1-2"))
    detail = await fleet.get(f"/api/vehicles/{CAB}?hours=0&limit=160")
    assert detail["vehicle"] == await fleet.truck()
    [found] = detail["alerts"]
    assert [found] == await fleet.alerts()
    assert read_by_pages("a", "screens", "words") | {"id", "mechanic_label", "labeled_by"} <= found.keys()
    for point in detail["history"]:
        assert {"ts_utc", "kmh", "wheels", "lat", "lon"} <= point.keys()
    [hitch] = detail["hitch_history"]
    assert {"id", "trailer", "from_utc", "to_utc"} <= hitch.keys()


async def test_numbers_out_of_range_do_not_break_the_page(fleet):
    await fleet.send(*(alarm(f"1-{i}", ts=datetime.now(UTC) - timedelta(minutes=3 - i)) for i in range(3)))
    huge = "9" * 30

    async def history(query):
        return [point["rec_id"] for point in (await fleet.get(f"/api/vehicles/{CAB}?{query}"))["history"]]

    everything = ["1-0", "1-1", "1-2"]
    assert await history(f"limit={huge}") == everything
    assert await history(f"hours={huge}") == everything
    assert await history("hours=-5") == everything
    assert await history("limit=0") == await history("limit=-7") == ["1-2"]
    assert len((await fleet.get(f"/api/alerts?limit={huge}"))["alerts"]) == 3
    assert len((await fleet.get("/api/alerts?limit=0"))["alerts"]) == 1


async def test_flags_in_addresses_are_ones_and_zeros(fleet):
    await fleet.send(alarm("1-1"), alarm("1-2", wheel="P2-L"))
    answered, waiting = sorted(item["id"] for item in await fleet.alerts())
    await fleet.client.post(f"/api/alerts/{answered}/label", json={"label": "bearing"})

    assert [item["id"] for item in (await fleet.get("/api/alerts?limit=200&unreviewed=1"))["alerts"]] == [
        waiting
    ]
    assert len((await fleet.get("/api/alerts?limit=200&unreviewed=0"))["alerts"]) == 2
    for flag, rows, name in (("1", 1, "labeled"), ("0", 2, "all")):
        file = await fleet.client.get(f"/api/export/ml?format=jsonl&labeled_only={flag}")
        assert len(file.text.splitlines()) == rows
        assert file.headers["content-disposition"].endswith(f'_{name}.jsonl"')


@pytest.mark.parametrize("body", [b"", b"{}"])
async def test_buttons_without_data_need_no_body(fleet, body):
    for path in ("ota/deactivate", f"devices/{CAB}/erase-locations", f"devices/{CAB}/rotate-key"):
        response = await fleet.client.post(f"/api/{path}", content=body)
        assert (response.status_code, response.json()["ok"]) == (200, True), path


async def test_missing_data_is_an_error_that_the_page_can_show(fleet):
    for path in ("alerts/1/label", "devices", "admin/fault-mode", "ota/releases"):
        for body in (b"", b"{}", b"[]", b"{", b'{"label":"\\ud800"}'):
            headers = {"Content-Type": "application/json"}
            response = await fleet.client.post(f"/api/{path}", content=body, headers=headers)
            assert 400 <= response.status_code < 500, (path, body)
            assert isinstance(response.json()["error"], str), (path, body)


@pytest.mark.parametrize("dev_id", ["CAB_FFFFFF", "ab", "x" * 300, "%D0%9A%D0%90%D0%91", "a%00b", "a%0A"])
async def test_wrong_id_is_an_unknown_truck(fleet, dev_id):
    truck = await fleet.client.get(f"/api/vehicles/{dev_id}")
    assert answer_of(truck) == (404, {"error": "vehicle_not_found"})
    for method, path in (
        ("PATCH", ""),
        ("DELETE", ""),
        ("POST", "/rotate-key"),
        ("POST", "/erase-locations"),
    ):
        response = await fleet.client.request(method, f"/api/devices/{dev_id}{path}", json={"label": "x"})
        assert answer_of(response) == (404, {"error": "device_not_found"}), (method, path)


async def test_answer_to_an_unknown_alarm_is_refused(fleet):
    for alert_id, status in (("999", 404), ("0", 422), ("9" * 30, 422), ("abc", 422)):
        response = await fleet.client.post(f"/api/alerts/{alert_id}/label", json={"label": "bearing"})
        assert response.status_code == status and response.json()["error"], alert_id


async def test_long_names_are_cut(fleet):
    names = {"fleet_name": "Ї" * 100, "label": " " + "Є" * 100}
    added = await fleet.client.post("/api/devices", json={"dev_id": "CAB_000001", **names})
    changed = await fleet.client.patch(f"/api/devices/{CAB}", json=names)
    assert (added.status_code, changed.status_code) == (201, 200)
    for response in (added, changed):
        cab = response.json()["device"]
        assert (cab["fleet_name"], cab["label"]) == ("Ї" * 64, "Є" * 80)


async def test_stranger_who_asks_for_firmware_does_not_hold_up_an_alarm(fleet):
    """Each request once held a connection to the database and waited for another one."""
    headers = {"X-Device-Id": CAB, "X-Device-Key": "wrong", "Cookie": "dispatcher=x"}
    asked = [fleet.stranger.get("/api/ota/download/1.0.0", headers=headers) for _ in range(40)]
    async with asyncio.timeout(15):
        *answers, _ = await asyncio.gather(*asked, fleet.send(alarm("1-2")))
    assert {response.status_code for response in answers} == {401}


async def test_page_of_another_site_cannot_start_an_export(fleet):
    response = await fleet.client.get("/api/export/ml", headers={"Sec-Fetch-Site": "cross-site"})
    assert answer_of(response) == (403, {"error": "csrf_rejected"})
