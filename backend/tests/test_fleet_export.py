"""Alarms with the answers of mechanics as a file (app/fleet/export.py)."""

import csv
import io
import json
import re

from app.fleet import service
from tests.fleet_tools import CAB, alarm, record

COLUMNS = (
    "alert_id,dev_id,rec_id,ts_utc,fleet_name,tractor,trailer,unbound,alert_type,alarm_id,firmware_severity,"
    "wheel_code,firmware_reason,max_temp_c,max_delta_c,kmh,vbus,lat,lon,mechanic_label,mechanic_note,"
    "labeled_by,labeled_utc,wheels_json"
)


async def download(fleet, file_format: str, *, labeled_only: int = 1) -> str:
    """The text of the file, exactly as it is."""
    response = await fleet.client.get(f"/api/export/ml?format={file_format}&labeled_only={labeled_only}")
    assert response.status_code == 200, response.text
    assert response.headers["content-disposition"].endswith(f'.{file_format}"')
    return response.content.decode()


async def label(fleet, alert_id: int, note: str, actor: str = "tg:mechanic") -> None:
    """An answer from the Telegram group: there a person also chooses the own name."""
    async with fleet.sessions() as session:
        await service.label_alert(session, alert_id, "bearing", note=note, actor=actor)
        await session.commit()


async def test_csv_opens_in_excel_with_the_answers_of_mechanics(fleet):
    await fleet.send(
        alarm("1-69", wheel="P3-R", reason="ML_BEARING_IMPULSE", sev=2, hot_temp=76.0),
        alarm("1-70", hot_temp=105.0, ts="2026-12-20T12:05:00Z"),
    )
    newest = (await fleet.alerts())[0]["id"]
    answer = {"label": "brake_caliper", "note": "=CMD|' /C calc'!A0"}
    assert (await fleet.client.post(f"/api/alerts/{newest}/label", json=answer)).status_code == 200

    text = await download(fleet, "csv")
    assert text[0] == "\ufeff"  # without the mark Excel shows Ukrainian letters as garbage
    assert text[1:].splitlines()[0] == COLUMNS
    [row] = csv.DictReader(io.StringIO(text[1:], newline=""))
    labeled_utc, wheels = row.pop("labeled_utc"), json.loads(row.pop("wheels_json"))
    assert row == {
        "alert_id": str(newest),
        "dev_id": CAB,
        "rec_id": "1-70",
        "ts_utc": "2026-12-20T12:05:00Z",
        "fleet_name": "Львів-Транс",
        "tractor": "TR_001",
        "trailer": "TL_042",
        "unbound": "0",
        "alert_type": "alarm",
        "alarm_id": "12",
        "firmware_severity": "3",
        "wheel_code": "P3-L",
        "firmware_reason": "TEMP_CRITICAL_BRAKE",
        "max_temp_c": "105.0",
        "max_delta_c": "62.0",
        "kmh": "78",
        "vbus": "5.04",
        "lat": "49.8412",
        "lon": "23.8124",
        "mechanic_label": "brake_caliper",
        "mechanic_note": "'=CMD|' /C calc'!A0",
        "labeled_by": "web:dispatcher",
    }
    assert re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ", labeled_utc)
    assert [(w["w"], w["c"], w["sev"]) for w in wheels][2] == ("P3-L", 105.0, 3)


async def test_unanswered_alarms_are_exported_only_on_request(fleet):
    await fleet.send(alarm("1-2"), alarm("1-3", unbound=True), record("1-4"))
    assert await download(fleet, "jsonl") == ""
    assert len((await download(fleet, "csv")).splitlines()) == 1

    rows = [json.loads(line) for line in (await download(fleet, "jsonl", labeled_only=0)).splitlines()]
    assert [(row["rec_id"], row["unbound"], row["mechanic_label"]) for row in rows] == [
        ("1-3", True, "unreviewed"),
        ("1-2", False, "unreviewed"),
    ]
    assert ",".join(rows[0]).replace("wheels", "wheels_json") == COLUMNS
    assert len(rows[0]["wheels"]) == 4


async def test_broken_sensor_does_not_get_the_reason_of_another_wheel(fleet):
    """The firmware gives no reason for it, and the record is about the alarm of P3-L."""
    both = alarm("1-3", ts="2026-12-20T12:01:00Z", rec_type="state")
    both["wheels"][3].update(c=0.0, sev=2, open=True)
    await fleet.send(alarm("1-2"), both)
    rows = [json.loads(line) for line in (await download(fleet, "jsonl", labeled_only=0)).splitlines()]
    fields = ("rec_id", "wheel_code", "firmware_severity", "firmware_reason", "alarm_id")
    assert [tuple(row[name] for name in fields) for row in rows] == [
        ("1-3", "P3-R", 2, "NORMAL", 0),
        ("1-2", "P3-L", 3, "TEMP_CRITICAL_BRAKE", 12),
    ]


async def test_made_up_names_are_not_exported(fleet):
    await fleet.send(record("1-2", ts="2026-12-20T11:00:00Z"))
    guess = {"tractor": "TR_F00", "trailer": "TL_100", "wheels": []}
    await fleet.send(record("2-3", rec_type="module_lost", wheel="P0", **guess))
    [row] = csv.DictReader(io.StringIO((await download(fleet, "csv", labeled_only=0))[1:], newline=""))
    assert (row["rec_id"], row["tractor"], row["trailer"]) == ("2-3", "TR_001", "TL_042")


async def test_values_that_the_cab_did_not_know_are_empty_cells(fleet):
    await fleet.send(alarm("1-2", kmh=-1, lat=0, lon=0, vbus=None, wheels=[]))
    [row] = csv.DictReader(io.StringIO((await download(fleet, "csv", labeled_only=0))[1:], newline=""))
    names = ("max_temp_c", "kmh", "vbus", "lat", "lon", "mechanic_note", "labeled_by", "labeled_utc")
    assert {row[name] for name in names} == {""}
    assert row["wheels_json"] == "[]"


async def test_csv_text_cannot_start_a_formula_wherever_it_is_split(fleet):
    notes = {
        "ремонт; все добре, -5": "ремонт; все добре, -5",
        "x;=1+1": "x;'=1+1",
        'a, "b";"=1+1"': 'a, "b";"\'=1+1"',
        "x\t=1\r+1\n -1\n\n@A1": "x\t'=1\r'+1\n '-1\n\n'@A1",
        " \t@SUM(A1)": "' \t'@SUM(A1)",
        "-1": "'-1",
    }
    change = {"fleet_name": "Київ;=1+1", "label": "=1+1;=1+1"}
    assert (await fleet.client.patch(f"/api/devices/{CAB}", json=change)).status_code == 200
    await fleet.send(*(alarm(f"1-{i + 2}", trailer=f"TL_{i}") for i in range(len(notes))))
    for item, note in zip(await fleet.alerts(), notes, strict=True):
        await label(fleet, item["id"], note, actor=note)
    text = (await download(fleet, "csv"))[1:]

    # Like a spreadsheet with Ukrainian settings: it splits at ";" and ends a row at a lone CR too.
    for separator in ",;\t":
        cells = csv.reader(io.StringIO(text, newline=None), delimiter=separator)
        assert [c for row in cells for c in row if c.strip()[:1] in tuple("=+-@")] == []
    rows = list(csv.DictReader(io.StringIO(text, newline="")))
    assert [(r["mechanic_note"], r["labeled_by"]) for r in rows] == [(n, n) for n in notes.values()]
    assert {r["fleet_name"] for r in rows} == {"Київ;'=1+1"}


async def test_nul_does_not_hide_a_formula_sign(fleet):
    await fleet.send(alarm("1-2"))
    [item] = await fleet.alerts()
    answer = {"label": "bearing", "note": "\0=1+1"}
    assert (await fleet.client.post(f"/api/alerts/{item['id']}/label", json=answer)).status_code == 200
    [row] = csv.DictReader(io.StringIO((await download(fleet, "csv"))[1:], newline=""))
    assert row["mechanic_note"] == "'=1+1"


async def test_jsonl_has_one_safe_line_per_alarm(fleet):
    # Some readers end a line at U+2028 or U+0085, and a terminal obeys 0x9b.
    notes = ["тепло\u2028ще раз\x9b31m\x1b[2J", 'рядок\r\nдругий "\\\x85\u2029\x7f']
    await fleet.client.patch(f"/api/devices/{CAB}", json={"fleet_name": "Київ\u2028\x9b"})
    await fleet.send(alarm("1-2"), alarm("1-3", wheel="P2-L"))
    for item, note in zip(await fleet.alerts(), notes, strict=True):
        await label(fleet, item["id"], note, actor=note)

    text = await download(fleet, "jsonl")
    assert not re.search("[\x00-\x09\x0b-\x1f\x7f-\x9f\u2028\u2029]", text)
    rows = [json.loads(line) for line in text.splitlines()]
    assert [(row["mechanic_note"], row["labeled_by"]) for row in rows] == [(note, note) for note in notes]
    assert {row["fleet_name"] for row in rows} == {"Київ\u2028\x9b"}
    assert "Київ" in text  # letters stay readable


async def test_half_of_a_surrogate_pair_cannot_break_the_export(fleet):
    broken = alarm("1-2", wheel="\ud800", reason="\ud800", tractor="\ud800")
    body = json.dumps({"v": 1, "dev": CAB, "fw": "3.0.0", "recs": [broken]}).encode()
    assert (await fleet.post(body)).json()["ack"] == ["1-2"]
    [item] = await fleet.alerts()
    url = f"/api/alerts/{item['id']}/label"
    refused = await fleet.client.post(url, content=rb'{"label": "bearing", "note": "\ud800"}')
    assert refused.status_code == 422
    for file_format in ("csv", "jsonl"):
        assert "1-2" in await download(fleet, file_format, labeled_only=0)
