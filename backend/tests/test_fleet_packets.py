import json
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from sqlalchemy import select

from app.fleet.models import CabRecord
from app.fleet.packets import (
    IngestRecord,
    ValidationError,
    clean_ingest_body,
    read_json,
    validate_ingest_batch,
)
from app.fleet.words import REASON_UK, format_wheel_uk
from tests.fleet_tools import CAB, alarm, record

INF, NAN = float("inf"), float("nan")

# Printed by QueueCodec.cpp itself: a red alarm, the first record after a start (no clock, place, speed or
# modules yet) and a damaged one with the largest numbers and a broken name of the trailer.
FIRMWARE_BATCH = (
    rb'{"v":1,"dev":"CAB_A1B2C3D4E5F","fw":"3.10.10-beta.10","recs":['
    rb'{"id":"17-4211","t":"2026-12-20T12:00:00Z","type":"alarm","lat":49.84120,"lon":23.81240,"kmh":79,'
    rb'"vbus":5.04,"tractor":"TR_001","trailer":"TL_042","unbound":false,"alarmId":42,"wheel":"P3-L",'
    rb'"reason":"TEMP_CRITICAL_BRAKE","wheels":[{"w":"T1-L","c":41.5,"vib":0,"sev":0},'
    rb'{"w":"T1-R","c":-1.2,"vib":1,"sev":0},{"w":"P3-L","c":104.5,"vib":2,"sev":3},'
    rb'{"w":"P3-R","c":0.0,"vib":0,"sev":2,"open":true}]},'
    rb'{"id":"4294967295-4294967295","t":"1970-01-01T00:00:00Z","type":"state","lat":0.00000,"lon":0.00000,'
    rb'"kmh":-1,"vbus":65.53,"tractor":"","trailer":"","unbound":false,"alarmId":0,"wheel":"OK",'
    rb'"reason":"NORMAL","wheels":[]},'
    rb'{"id":"18-1","t":"2106-02-07T06:28:15Z","type":"module_lost","lat":-2147.48365,"lon":2147.48365,'
    rb'"kmh":220,"vbus":0.00,"tractor":"TR_00001","trailer":"T"' + b"\x01\xff" + rb'\","unbound":true,'
    rb'"alarmId":65535,"wheel":"P0","reason":"NORMAL","wheels":[{"w":"P7-L","c":3276.7,"vib":255,"sev":255},'
    rb'{"w":"P2-R","c":-3276.8,"vib":255,"sev":255}],"muted":true}]}'
)


def parse(item: dict[str, Any]) -> IngestRecord:
    return validate_ingest_batch({"v": 1, "dev": CAB, "fw": "3.0.0", "recs": [item]}).records[0]


def cab_body(**texts: bytes) -> bytes:
    """One alarm as QueueCodec.cpp prints it. The three texts come over the radio byte for byte."""
    texts = {"tractor": b"TR_001", "trailer": b"TL_042", "wheel": b"P3-L"} | texts
    return (
        b'{"v":1,"dev":"CAB_A1B2C3","fw":"3.0.0","recs":[{"id":"1-2","t":"2026-12-20T12:00:00Z",'
        b'"type":"alarm","lat":49.84120,"lon":23.81240,"kmh":80,"vbus":5.04,"tractor":"%(tractor)b",'
        b'"trailer":"%(trailer)b","unbound":false,"alarmId":12,"wheel":"%(wheel)b",'
        b'"reason":"TEMP_CRITICAL_BRAKE","wheels":[{"w":"P3-L","c":102.4,"vib":2,"sev":3},'
        b'{"w":"P3-R","c":45.0,"vib":0,"sev":0}]}]}'
    ) % {key.encode(): value for key, value in texts.items()}


def is_now(moment: datetime) -> bool:
    return abs(datetime.now(UTC) - moment) < timedelta(seconds=30)


def test_batch_printed_by_the_firmware():
    batch = validate_ingest_batch(read_json(FIRMWARE_BATCH))
    assert (batch.dev_id, batch.fw) == ("CAB_A1B2C3D4E5F", "3.10.10-beta.10")
    red, first, damaged = batch.records

    assert (red.rec_id, red.rec_type, red.reason) == ("17-4211", "alarm", "TEMP_CRITICAL_BRAKE")
    assert red.measured_at == datetime(2026, 12, 20, 12, tzinfo=UTC)
    assert (red.lat, red.lon, red.kmh, red.vbus) == (49.8412, 23.8124, 79, 5.04)
    assert (red.tractor, red.trailer, red.unbound, red.alarm_id) == ("TR_001", "TL_042", False, 42)
    assert [(w.code, w.temp_c, w.vib_level, w.sev, w.sensor_open) for w in red.wheels] == [
        ("T1-L", 41.5, 0, 0, False),
        ("T1-R", -1.2, 1, 0, False),
        ("P3-L", 104.5, 2, 3, False),
        ("P3-R", None, 0, 2, True),
    ]
    assert (red.severity, red.wheel, red.hottest_wheel, red.max_temp_c) == (3, "P3-L", "P3-L", 104.5)

    assert first.rec_id == "4294967295-4294967295" and is_now(first.measured_at)
    assert (first.lat, first.lon, first.kmh, first.vbus) == (None, None, None, None)
    assert (first.tractor, first.trailer, first.wheels, first.severity) == ("", "", (), 0)

    assert is_now(damaged.measured_at) and (damaged.lat, damaged.lon) == (None, None)
    assert (damaged.tractor, damaged.trailer, damaged.wheel) == ("TR_00001", "?", "P0")
    assert (damaged.unbound, damaged.muted, damaged.alarm_id, damaged.kmh) == (True, True, 65535, 220)
    assert [(w.code, w.temp_c, w.vib_level, w.sev) for w in damaged.wheels] == [("P2-R", None, 0, -1)]


def test_short_names_of_wheel_values():
    wheels = [{"w": "P3-L", "c": 102.4, "v": 2, "s": 3}, {"w": "P3-R", "c": 45.0, "v": 0, "s": 0}]
    parsed = parse(alarm("1-1", wheels=wheels))
    assert (parsed.severity, parsed.max_temp_c, parsed.max_delta_c) == (3, 102.4, 57.4)
    assert (parsed.hottest_wheel, parsed.wheels[0].vib_level) == ("P3-L", 2)


def test_lost_module_is_yellow():
    parsed = parse(record(rec_type="module_lost", wheel="P0", wheels=[]))
    assert (parsed.severity, parsed.wheel, parsed.hottest_wheel) == (2, "P0", "P0")


def test_moving_with_red_is_red_even_without_wheels():
    assert parse(record(rec_type="moving_with_red", wheel="P3-L", wheels=[])).severity == 3


def test_firmware_3_0_sends_3_for_a_healthy_wheel():
    wheels = [{"w": "P3-L", "c": 42.0, "vib": 0, "sev": 3}, {"w": "P3-R", "c": 43.0, "vib": 0, "sev": 3}]
    parsed = parse(record(wheels=wheels))
    assert (parsed.severity, [w.sev for w in parsed.wheels]) == (0, [0, 0])
    # The same number is red when a sensor is broken, the wheel is hot or there is an alarm.
    assert parse(record(wheels=[wheels[0], wheels[1] | {"open": True}])).severity == 3
    assert parse(record(wheels=[wheels[0], wheels[1] | {"c": 70.0}])).severity == 3
    assert parse(record(wheels=wheels, alarmId=9)).severity == 3


def test_firmware_3_0_sends_5_for_danger_and_6_for_an_open_sensor():
    wheels = [{"w": "P3-L", "c": 620.0, "vib": 2, "sev": 5}, {"w": "P3-R", "c": 0.0, "vib": 0, "sev": 6}]
    parsed = parse(alarm("2-2", wheels=wheels))
    # 0.0 of the open sensor is not a temperature, so there is no difference on the axle.
    assert (parsed.severity, parsed.max_temp_c, parsed.max_delta_c) == (3, 620.0, 0.0)
    assert (parsed.wheels[1].sensor_open, parsed.wheels[1].temp_c) == (True, None)


def test_broken_sensor_is_named_and_has_no_temperature():
    # The cab raises no alarm for it: the record names no wheel, only marks one as open.
    item = record(wheel="OK")
    item["wheels"][3].update(c=0.0, sev=2, open=True)
    parsed = parse(item)
    assert (parsed.severity, parsed.hottest_wheel) == (2, "P3-R")
    assert (parsed.max_temp_c, parsed.max_delta_c, parsed.wheels[3].temp_c) == (44.5, 0.5, None)


def test_hot_axle_is_compared_with_the_other_axles_of_its_vehicle():
    temps = {"T1-L": 200.0, "P1-L": 40.0, "P1-R": 42.0, "P3-L": 95.0, "P3-R": 97.0}
    wheels = [{"w": code, "c": temp, "vib": 0, "sev": 0} for code, temp in temps.items()]
    assert parse(alarm("1-1", reason="AXLE_TEMP_HIGH", wheels=wheels)).max_delta_c == 55.0
    assert parse(alarm("1-1", reason="TEMP_DELTA_HIGH", wheels=wheels)).max_delta_c == 2.0


@pytest.mark.parametrize(
    "bad",
    [
        {"v": 2},
        {"v": True},
        {"dev": "no spaces allowed"},
        {"dev": "CAB_01\n"},
        {"dev": None},
        {"recs": []},
        {"recs": ["text"]},
        {"recs": [record()] * 65},
        {"recs": [record("=1-1")]},
        {"recs": [record("1-1\n")]},
        {"recs": [record(None)]},
        {"recs": [record(rec_type="party")]},
    ],
    ids=str,
)
def test_batch_without_identity_is_refused(bad):
    good = {"v": 1, "dev": CAB, "recs": [record()]}
    assert len(validate_ingest_batch(good).records) == 1
    with pytest.raises(ValidationError):
        validate_ingest_batch(good | bad)


@pytest.mark.parametrize(
    ("field", "values", "stored", "expected"),
    [
        ("kmh", (259, -1, NAN, INF, 10**400, "80", True, None), "kmh", None),
        ("vbus", (65.4, -0.1, NAN, "5"), "vbus", None),
        ("lat", (99.0, -INF, "x", None), "lon", None),
        ("lon", (199.0, 10**400, NAN), "lat", None),
        ("wheel", ("X9-Z", "T9", "P3-L\0", 7, ["P3-L"]), "wheel", ""),
        ("tractor", ("TR 1;", "TR\0", "\ud800", "T" * 17), "tractor", ""),
        ("trailer", ("TL<1>", "TL\0", "T" * 17), "trailer", "?"),
        ("alarmId", (-1, 70000, 2**63, NAN, "x"), "alarm_id", 0),
        ("reason", ("=CMD|calc", "A\0", "\ud800", "R" * 41), "reason", "UNKNOWN"),
        ("wheels", ("none", None, {}, [None, 7, {"w": "OK", "c": 40.0}, {"w": "T0-L"}]), "wheels", ()),
    ],
)
def test_impossible_value_becomes_empty_and_the_alarm_stays(field, values, stored, expected):
    for value in values:
        parsed = parse(alarm("9-1", reason="TEMP_DELTA_HIGH") | {field: value})
        assert getattr(parsed, stored) == expected, value
        assert (parsed.rec_id, parsed.rec_type) == ("9-1", "alarm")
        assert parsed.severity >= 2, value


def test_possible_values_at_the_limits_are_kept():
    parsed = parse(record(kmh=220, vbus=65, lat=-90, lon=180, alarmId=65535, trailer="", hot_temp=650))
    assert (parsed.kmh, parsed.vbus, parsed.lat, parsed.lon) == (220, 65.0, -90.0, 180.0)
    assert (parsed.alarm_id, parsed.trailer, parsed.max_temp_c) == (65535, "", 650.0)


@pytest.mark.parametrize(
    "ts",
    [
        "1970-01-01T00:00:00Z",
        "0001-01-01T00:00:00+14:00",
        "2069-01-01T00:00:00Z",
        "9999-12-31T23:59:59-14:00",
        "not a date",
        "2026-12-20\0",
        "\ud800",
        "",
        None,
        1797768000,
    ],
    ids=ascii,
)
def test_impossible_time_becomes_the_time_of_receipt(ts):
    assert is_now(parse(record() | {"t": ts}).measured_at)


@pytest.mark.parametrize("ts", ["2026-12-20T12:00:00.9Z", "2026-12-20T14:00:00+02:00", "2026-12-20T12:00:00"])
def test_time_is_stored_in_utc_with_whole_seconds(ts):
    parsed = parse(record(ts=ts)).measured_at
    assert (parsed, parsed.utcoffset()) == (datetime(2026, 12, 20, 12, tzinfo=UTC), timedelta(0))


def test_muted_is_true_only_for_a_json_true():
    values = (True, False, "true", 1, None, [True])
    assert [parse(record(muted=value)).muted for value in values] == [True] + [False] * 5
    assert parse(record()).muted is False


def test_severity_of_the_alarm_is_two_or_three():
    values = (2, 3, 0, 1, 4, 255, -2, 2.5, "3", True, None, [3])
    assert [parse(alarm("1-2", alarmSev=value)).alarm_sev for value in values] == [2, 3] + [None] * 10
    assert parse(alarm("1-2")).alarm_sev is None


def test_knock_sensor_is_silent_only_for_a_json_true():
    values = (True, False, "true", 1, None, [True])
    item = record(wheels=[{"w": "P3-L", "c": 44.5, "vib": 0, "sev": 0, "silent": value} for value in values])
    assert [wheel.silent for wheel in parse(item).wheels] == [True] + [False] * 5
    assert [wheel.silent for wheel in parse(record()).wheels] == [False] * 4


@pytest.mark.parametrize("healthy", [0, 3], ids=["today", "firmware 3.0"])
def test_silent_knock_sensor_changes_nothing_but_its_own_mark(healthy):
    left = {"w": "P3-L", "c": 48.0, "vib": 1, "sev": healthy}
    right = {"w": "P3-R", "c": 43.0, "vib": 0, "sev": healthy}
    before = parse(record(wheels=[left, right]))
    after = parse(record(wheels=[left, right | {"silent": True}]))
    assert [wheel.silent for wheel in after.wheels] == [False, True]
    assert replace(after, wheels=before.wheels, raw=before.raw) == before
    assert [replace(wheel, silent=False) for wheel in after.wheels] == list(before.wheels)


def test_broken_sensor_is_named_while_its_module_is_silent():
    item = record()
    item["wheels"][0].update(c=0.0, sev=1, open=True)
    assert (parse(item).severity, parse(item).hottest_wheel) == (2, "T1-L")
    item["wheels"][3]["sev"] = 2  # this module is heard
    assert parse(item).hottest_wheel == "P3-R"


def test_bad_wheel_sample_does_not_change_the_others():
    item = record(hot_temp=-3276.8)
    item["wheels"][0].update(vib=200, sev=77)
    parsed = parse(item)
    assert [w.sev for w in parsed.wheels] == [-1, 0, 0, 0]
    assert [w.temp_c for w in parsed.wheels] == [41.0, 41.5, None, 43.0]
    assert (parsed.wheels[0].vib_level, parsed.max_temp_c) == (0, 43.0)

    # A healthy board with firmware 3.0 (3 = healthy) must not turn red because of one unknown state.
    for wheel in item["wheels"][1:]:
        wheel["sev"] = 3
    assert parse(item).severity == 0


def test_normal_body_is_not_changed():
    assert clean_ingest_body(cab_body()) == cab_body()


@pytest.mark.parametrize("field", ["tractor", "trailer", "wheel"])
@pytest.mark.parametrize(
    "bad", [b'"', b"\\", b"\xff\xfe", b"\n\x01", b"\0", b'","id":"', b"\\ud800", b"\\u0000", b'P3"L']
)
def test_text_from_the_radio_cannot_break_the_json(field, bad):
    [parsed] = validate_ingest_batch(read_json(cab_body(**{field: bad}))).records
    assert (parsed.rec_id, parsed.rec_type, parsed.kmh, parsed.severity) == ("1-2", "alarm", 80, 3)
    assert getattr(parsed, field) == {"tractor": "", "trailer": "?", "wheel": ""}[field]


@pytest.mark.parametrize(
    "body",
    [b"", b"{", b"\xff", b"[" * 60_000, b'{"a":' * 10_000, b'{"v":' + b"9" * 5000 + b"}"],
    ids=lambda body: ascii(body[:6]),
)
def test_unreadable_json_is_refused(body):
    with pytest.raises(ValidationError, match="^invalid_json$"):
        read_json(body)


def test_nesting_is_limited():
    batch = json.dumps({"v": 1, "dev": CAB, "recs": [record("9-1", extra="@")]})

    def nested(depth: int) -> bytes:
        return batch.replace('"@"', "[" * depth + "]" * depth).encode()

    for depth in (40, 980, 9980, 30_000):
        with pytest.raises(ValidationError, match="^invalid_json$"):
            read_json(nested(depth))
    # A newer cab may nest a little more than today.
    assert validate_ingest_batch(read_json(nested(20))).records[0].rec_id == "9-1"


def test_raw_is_what_the_cab_sent_without_the_place():
    item = record(kmh=259, vbus="?", new_field={"a": [1, None, True, "ї"]})
    assert parse(item).raw == {key: value for key, value in item.items() if key not in ("lat", "lon")}


async def test_values_that_postgresql_refuses_do_not_stop_the_queue(fleet):
    odd = alarm("7-1") | {
        "t": "0001-01-01T00:00:00+14:00",
        "kmh": 10**30,
        "alarmId": 2**63,
        "wheel": "\ud800",
        "text": "a\0b\udfffї",
        "key\0\ud800": [{"deep": "\0"}],
        "numbers": [NAN, INF, -INF, 1e308, 5e-324, 2**63, "@"],
    }
    body = {"v": 1, "dev": CAB, "fw": "3.0\0\ud800", "recs": [odd, alarm("7-2")]}
    # The longest integer that Python reads.
    response = await fleet.post(json.dumps(body).replace('"@"', "9" * 4300).encode())
    assert (response.status_code, response.json()["ack"]) == (200, ["7-1", "7-2"])

    async with fleet.sessions() as session:
        stored = await session.scalar(select(CabRecord).where(CabRecord.rec_id == "7-1"))
    assert (stored.raw["text"], stored.raw["key??"], stored.raw["wheel"]) == ("a?b?ї", [{"deep": "?"}], "?")
    # PostgreSQL writes 1e308 with all its digits, so it comes back as an integer.
    assert stored.raw["numbers"] == [None, None, None, 10**308, 5e-324, 2**63, 10**4300 - 1]
    assert (stored.kmh, stored.alarm_id, stored.severity) == (None, 0, 3)
    assert is_now(stored.measured_at)
    assert (await fleet.truck())["fw"] == "3.0?"


def test_every_reason_of_the_firmware_has_words():
    # decodeReasonCode() in firmware/include/ble_lr_protocol_v2.h
    codes = (
        "NORMAL TEMP_CRITICAL_BRAKE TEMP_DELTA_HIGH ML_BEARING_IMPULSE BASELINE_ZSCORE_DRIFT VIB_SPIKE "
        "COBBLESTONE_FILTERED POTHOLE_GUARD SENSOR_WEAK_SIGNAL AXLE_TEMP_HIGH ALL_WHEELS_HOT"
    ).split()
    for code in codes:
        assert parse(record(reason=code)).reason == code
        assert REASON_UK[code]


def test_wheel_in_words():
    words = {
        "P3-L": "Причіп · вісь 3 · ліве (P3-L)",
        "T1-R": "Тягач · вісь 1 · праве (T1-R)",
        "P0": "Причіп (модуль)",
        "T0": "Тягач (модуль)",
        "OK": "OK",
        "": "—",
    }
    assert {code: format_wheel_uk(code) for code in words} == words
