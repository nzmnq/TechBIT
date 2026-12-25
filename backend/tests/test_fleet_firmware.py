"""Updates of the cab screen over the air: from the upload in the panel to the download by the cab."""

import asyncio
import base64
import hashlib

from httpx import Response

from app.fleet.service import MAX_FIRMWARE
from tests.fleet_tools import CAB, record

IMAGE = b"\xe9" + bytes(range(256)) * 300
OTHER_IMAGE = b"\xe9 another build" * 100
SIG = "0123456789abcdef" * 8


async def upload(fleet, version: str = "3.3.0", image: bytes = IMAGE, **fields) -> Response:
    body = {"version": version, "activate": True, "data_b64": base64.b64encode(image).decode(), **fields}
    return await fleet.client.post("/api/ota/releases", json=body)


async def offer(fleet, installed: str = "3.0.0") -> dict | None:
    return (await fleet.send(record(), fw=installed))["fw"]


async def download(fleet, version: str = "3.3.0", dev_id: str = CAB, key: str | None = None) -> Response:
    """With the two headers that ModemTask.cpp sends."""
    headers = {"X-Device-Id": dev_id, "X-Device-Key": fleet.keys[CAB] if key is None else key}
    return await fleet.stranger.get(f"/api/ota/download/{version}", headers=headers)


async def releases(fleet) -> dict[str, dict]:
    return {item["version"]: item for item in (await fleet.get("/api/ota/releases"))["releases"]}


def refusal(response: Response) -> tuple[int, str]:
    """The code as api() in web/app.js reads it."""
    body = response.json()
    return response.status_code, body.get("error") or body.get("detail")


async def test_cab_is_offered_the_active_update_and_downloads_it(fleet):
    uploaded = await upload(fleet, notes=" Пороги підшипника ", sig=SIG)
    assert uploaded.status_code == 201, uploaded.text
    release = uploaded.json()["release"]
    sha256 = hashlib.sha256(IMAGE).hexdigest()
    assert (release["sha256"], release["is_active"]) == (sha256, True)
    assert release["notes"] == "Пороги підшипника"

    found = await offer(fleet)
    assert found == {
        "ver": "3.3.0",
        "url": f"{fleet.settings.panel_url}/api/ota/download/3.3.0",
        "sha256": sha256,
        "size": len(IMAGE),
        "sig": SIG,
    }
    answer = await download(fleet)
    assert (answer.status_code, answer.content) == (200, IMAGE)
    # The cab compares this length with the size in the offer before it reads a byte.
    assert answer.headers["content-length"] == str(found["size"])
    assert "content-encoding" not in answer.headers
    assert answer.headers["x-firmware-sha256"] == sha256


async def test_only_a_newer_version_is_offered(fleet):
    await upload(fleet, "3.10.0")
    offered = ["3.9.0", "v3.9.9", "2.99.99"]
    left_alone = ["3.10.0", "v3.10.0", "3.10.1", "4.0.0", "", "unknown", "3.9", "3.9.0-beta", "3.9.0.1"]
    found = [fw for fw in offered + left_alone if await offer(fleet, fw) is not None]
    assert found == offered


async def test_update_is_offered_only_while_it_is_active(fleet):
    assert await offer(fleet) is None
    await upload(fleet, activate=False)
    assert await offer(fleet) is None
    started = await fleet.client.post("/api/ota/releases/3.3.0/activate")
    assert (started.status_code, started.json()["active"]["version"]) == (200, "3.3.0")
    assert (await offer(fleet))["ver"] == "3.3.0"
    stopped = await fleet.client.post("/api/ota/deactivate", json={})
    assert stopped.json() == {"ok": True, "active": None}
    assert await offer(fleet) is None


async def test_signature_is_checked_stored_and_offered(fleet):
    release = (await upload(fleet, sig=f" {SIG.upper()}\n")).json()["release"]
    assert release["sig"] == SIG
    assert (await offer(fleet))["sig"] == SIG

    # A bad signature is refused before anything is replaced.
    for bad in (SIG[:-1], SIG + "0", "g" + SIG[1:], f"sig={SIG}", SIG[:64] + " " + SIG[64:]):
        status, code = refusal(await upload(fleet, image=OTHER_IMAGE, sig=bad))
        assert (status, "Signature must be" in code) == (400, True), bad
    assert (await offer(fleet))["sig"] == SIG
    assert (await download(fleet)).content == IMAGE


async def test_same_version_again_replaces_the_image_and_its_signature(fleet):
    await upload(fleet, sig=SIG)
    # "v" is not a part of the version, and the new image must not inherit the old signature.
    assert (await upload(fleet, "v3.3.0", OTHER_IMAGE, activate=False)).status_code == 201
    [(version, release)] = (await releases(fleet)).items()
    assert (version, release["sig"], release["is_active"]) == ("3.3.0", "", False)
    # Another image under the same version: nobody has agreed yet to send it out.
    assert await offer(fleet) is None
    await fleet.client.post("/api/ota/releases/3.3.0/activate")
    found = await offer(fleet)
    assert (found["sha256"], found["size"], found["sig"]) == (
        hashlib.sha256(OTHER_IMAGE).hexdigest(),
        len(OTHER_IMAGE),
        "",
    )
    assert (await download(fleet)).content == OTHER_IMAGE


async def test_only_one_version_is_active(fleet):
    async def active() -> list[str]:
        return [version for version, item in (await releases(fleet)).items() if item["is_active"]]

    await upload(fleet, "3.3.0")
    await upload(fleet, "3.4.0")
    assert await active() == ["3.4.0"]
    # Once more the same one: it must not switch itself off.
    for version in ("3.4.0", "3.3.0"):
        assert (await fleet.client.post(f"/api/ota/releases/{version}/activate")).status_code == 200
        assert await active() == [version]
    assert (await fleet.get("/api/ota/releases"))["active"]["version"] == "3.3.0"
    assert (await offer(fleet))["ver"] == "3.3.0"


async def test_two_dispatchers_at_once_do_not_break_updates(fleet):
    uploads = await asyncio.gather(*(upload(fleet, version) for version in ("3.3.0", "3.4.0") * 3))
    assert {answer.status_code for answer in uploads} == {201}
    starts = [f"/api/ota/releases/{version}/activate" for version in ("3.3.0", "3.4.0") * 3]
    answers = await asyncio.gather(*(fleet.client.post(path) for path in starts))
    assert {answer.status_code for answer in answers} == {200}
    assert sorted(item["is_active"] for item in (await releases(fleet)).values()) == [False, True]


async def test_unknown_version_cannot_be_activated(fleet):
    await upload(fleet)
    for version in ("9.9.9", "nonsense"):
        answer = await fleet.client.post(f"/api/ota/releases/{version}/activate")
        assert refusal(answer) == (404, "ota_release_not_found")
    assert (await offer(fleet))["ver"] == "3.3.0"


async def test_reply_never_outgrows_the_buffer_of_the_cab(fleet, caplog):
    # The longest values that cab_screen_v2 accepts: five records and 191 characters of address.
    await upload(fleet, "999.999.999", sig=SIG)
    recs = [record(f"4294967295-429496729{i}") for i in range(5)]
    ids = [item["id"] for item in recs]
    body = {"v": 1, "dev": CAB, "fw": "3.0.0", "recs": recs}
    base, tail = "https://fleet.example/", "/api/ota/download/999.999.999"

    async def reply(padding: int) -> Response:
        fleet.settings.panel_url = base + "a" * padding
        return await fleet.post(body)

    padding = 191 - len(base + tail)
    longest = await reply(padding)
    assert longest.json()["ack"] == ids
    assert len(longest.json()["fw"]["url"]) == 191

    # The cab reads 1023 bytes and cuts off the rest without a word.
    padding += 1022 - len(longest.content)
    full = await reply(padding)
    assert (len(full.content), full.json()["fw"] is None) == (1022, False)
    assert "not offered" not in caplog.text
    # One more byte: the offer gives way, the acks stay whole.
    assert (await reply(padding + 1)).json() == {"ack": ids, "cfg": 1, "fw": None}
    assert "update 999.999.999 not offered" in caplog.text


async def test_download_needs_an_enabled_cab_or_a_login(fleet):
    await upload(fleet)
    other = await fleet.add("CAB_D4E5F6")
    refused = [
        await fleet.stranger.get("/api/ota/download/3.3.0"),
        await download(fleet, key="wrong"),
        await download(fleet, key=other),
        await download(fleet, dev_id=""),
        await download(fleet, dev_id="CAB_NOBODY"),
    ]
    assert (await download(fleet)).status_code == 200
    await fleet.client.patch(f"/api/devices/{CAB}", json={"enabled": False})
    refused.append(await download(fleet))
    assert [refusal(answer) for answer in refused] == [(401, "authentication_required")] * 6

    assert (await fleet.client.get("/api/ota/download/3.3.0")).content == IMAGE
    answer = await download(fleet, "9.9.9", "CAB_D4E5F6", other)
    assert refusal(answer) == (404, "ota_release_not_found")


async def test_key_of_a_cab_gives_no_control_over_updates(fleet):
    await upload(fleet, activate=False)
    headers = {"X-Device-Id": CAB, "X-Device-Key": fleet.keys[CAB]}
    body = {"version": "9.9.9", "data_b64": base64.b64encode(IMAGE).decode()}
    answers = [
        await fleet.stranger.post("/api/ota/releases", json=body, headers=headers),
        await fleet.stranger.post("/api/ota/releases/3.3.0/activate", headers=headers),
        await fleet.stranger.post("/api/ota/deactivate", headers=headers),
        await fleet.stranger.get("/api/ota/releases", headers=headers),
    ]
    assert [refusal(answer) for answer in answers] == [(401, "authentication_required")] * 4
    assert [item["is_active"] for item in (await releases(fleet)).values()] == [False]


async def test_unusable_uploads_are_refused_and_not_stored(fleet):
    for text in ("не base64", "abc", "6Q==\n", "data:application/octet-stream;base64,6Q=="):
        assert refusal(await upload(fleet, data_b64=text)) == (400, "invalid_base64_firmware"), text
    assert refusal(await upload(fleet, image=b"")) == (400, "Firmware file cannot be empty")
    for image in ("прошивка".encode(), b"\x7fELF", b"PK"):
        assert refusal(await upload(fleet, image=image)) == (400, "This is not an ESP32 image")
    for version in ("", "3.3", "3.3.0-beta", "3.3.0.1", "1000.0.0"):
        status, code = refusal(await upload(fleet, version))
        assert (status, "Version must follow" in code) == (400, True), version
    # The second one is stopped while the body is still being read.
    for size in (MAX_FIRMWARE + 1, MAX_FIRMWARE + 1024 * 1024):
        assert refusal(await upload(fleet, image=bytes(size))) == (413, "payload_too_large")
    assert await releases(fleet) == {}

    assert (await upload(fleet, image=b"\xe9" + bytes(MAX_FIRMWARE - 1))).status_code == 201


async def test_downloads_are_counted(fleet):
    await upload(fleet)
    await offer(fleet)
    await download(fleet, key="wrong")
    assert (await releases(fleet))["3.3.0"]["download_count"] == 0
    answers = await asyncio.gather(*(download(fleet) for _ in range(5)))
    assert {answer.status_code for answer in answers} == {200}
    assert (await releases(fleet))["3.3.0"]["download_count"] == 5
