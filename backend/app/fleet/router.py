"""The API of the dispatcher panel and POST /api/ingest for the screens in cabs."""

import asyncio
import base64
import logging
import time
from collections.abc import AsyncIterator
from datetime import UTC, datetime
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, Header, Path, Request, Response
from fastapi.responses import JSONResponse, StreamingResponse
from pydantic import AfterValidator, BaseModel, Field
from sqlalchemy import select, update
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import Settings
from app.fleet import auth, events, export, service, views
from app.fleet.messages import message_of
from app.fleet.models import Dispatcher, Firmware
from app.fleet.packets import ValidationError, read_json, validate_ingest_batch
from app.fleet.service import FleetError

logger = logging.getLogger(__name__)

CFG_VERSION = 1
# cab_screen_v2 keeps the reply in 1024 bytes together with the closing zero and cuts off the rest.
MAX_REPLY = 1022
SILENCE = 60  # seconds, longer than the cab waits for an answer
FAULT_TIME = 600  # seconds


class Crowd:
    """Many cabs come back together after an outage of the network.

    A screen waits 12 s for its answer and then sends the same records again. In a long queue the server
    would work only for screens that have already left, so the ones over the limit are told to come later.
    """

    AT_ONCE = 8  # connections to the database, the pool has 15, and the panel needs some too
    INSIDE = 150  # served in about 2 s

    def __init__(self) -> None:
        self.inside = 0
        self.turn = asyncio.Semaphore(self.AT_ONCE)

    def __enter__(self) -> None:
        if self.inside >= self.INSIDE:
            raise FleetError(503, "server_busy")
        self.inside += 1

    def __exit__(self, *_: object) -> None:
        self.inside -= 1


KEEPALIVE = 15

router = APIRouter(prefix="/api")
# One copy for all downloads: a slow client keeps it in memory until the end.
_image: dict[str, bytes] = {}


async def _session(request: Request) -> AsyncIterator[AsyncSession]:
    async with request.app.state.sessions() as session:
        yield session


# "function": the connection goes back to the pool before a slow client has read the answer.
Session = Annotated[AsyncSession, Depends(_session, scope="function")]


def _settings(request: Request) -> Settings:
    return request.app.state.settings


def _over_https(request: Request) -> bool:
    return _settings(request).panel_url.startswith("https://")


def _cookie(request: Request) -> str:
    # With this prefix the browser lets no neighbouring site of the same domain set the cookie.
    return "__Host-dispatcher" if _over_https(request) else "dispatcher"


def _own_page(request: Request) -> None:
    """Changes come only from the panel itself, not from another site open in the same browser."""
    site, origin = request.headers.get("sec-fetch-site"), request.headers.get("origin")
    if site is None and origin is not None:
        # An old browser, or a page over plain http: there browsers send only the Origin.
        site = "same-origin" if origin.partition("://")[2] == request.headers.get("host") else "cross-site"
    if site not in (None, "same-origin", "none"):
        raise FleetError(403, "csrf_rejected")


async def logged_in(request: Request) -> str:
    _own_page(request)
    async with request.app.state.sessions() as session:
        login = await auth.who(session, request.cookies.get(_cookie(request), ""))
    if login is None:
        raise FleetError(401, "authentication_required")
    return login


Login = Annotated[str, Depends(logged_in)]
panel = APIRouter(dependencies=[Depends(logged_in)])

# PostgreSQL cannot store NUL.
Text = Annotated[str, AfterValidator(lambda text: text.replace("\0", "").strip())]


def _cut(length: int) -> AfterValidator:
    return AfterValidator(lambda text: text[:length])


def _within(low: int, high: int) -> AfterValidator:
    """A number out of range is moved into it: a page with less data is better than an error."""
    return AfterValidator(lambda number: min(high, max(low, number)))


FleetName, Label = Annotated[Text, _cut(64)], Annotated[Text, _cut(80)]


# Screens in cabs


def _cab_key(request: Request) -> str:
    bearer = request.headers.get("authorization", "")
    return request.headers.get("x-device-key", "").strip() or (
        bearer[7:].strip() if bearer.lower().startswith("bearer ") else ""
    )


def _simulator_clock(request: Request) -> datetime | None:
    try:
        return datetime.fromtimestamp(int(request.headers.get("x-simulator-time", "")), UTC)
    except (ValueError, OverflowError, OSError):
        return None


def _fault(request: Request) -> str:
    mode, until = request.app.state.fault
    return mode if time.time() < until else "normal"


@router.post("/ingest")
@router.post("/v1/ingest")
async def ingest(request: Request, session: Session) -> Response:
    key, fault = _cab_key(request), _fault(request)
    if not key:
        raise FleetError(401, "invalid_device_key")
    if fault == "http_500":
        raise FleetError(500, "injected_fault_500")
    if fault == "silent":
        await asyncio.sleep(SILENCE)
        raise FleetError(503, "injected_silence")
    with request.app.state.ingest:
        return await _take(request, session, key, drop_ack=fault == "drop_ack")


async def _take(request: Request, session: AsyncSession, key: str, *, drop_ack: bool) -> Response:
    settings, turn = _settings(request), request.app.state.ingest.turn
    try:
        batch = validate_ingest_batch(read_json(await request.body()))
    except ValidationError as error:
        logger.warning("A batch was refused: %.200s", error)
        code = "invalid_json" if str(error) == "invalid_json" else "validation_error"
        raise FleetError(400, code) from None
    async with turn:
        cab = await service.authenticate(session, batch.dev_id, key)
        await session.commit()  # gives the connection back while the batch waits for its turn
    if cab is None:
        raise FleetError(401, "invalid_device_key")
    async with request.app.state.turns[batch.dev_id], turn:
        taken = await service.take_batch(
            session, cab, batch, telegram=bool(settings.alarm_chat_id), clock=_simulator_clock(request)
        )
        firmware = await service.is_offered(session, batch.fw)
        await session.commit()

    reply: dict[str, Any] = {"ack": [] if drop_ack else taken, "cfg": CFG_VERSION, "fw": None}
    if firmware is None:
        return JSONResponse(reply)
    offer = {
        "ver": firmware.version,
        "url": f"{settings.panel_url.rstrip('/')}/api/ota/download/{firmware.version}",
        "sha256": firmware.sha256,
        "size": firmware.size,
        "sig": firmware.sig,  # empty for an unsigned image: the cab then refuses to install it
    }
    response = JSONResponse(reply | {"fw": offer})
    if len(response.body) > MAX_REPLY:
        # The ack matters more: without it the cab sends the same records again.
        logger.warning("%s: update %s not offered, the reply is too long", batch.dev_id, firmware.version)
        return JSONResponse(reply)
    return response


@router.post("/simulator/reset")
async def reset_simulator(
    request: Request, session: Session, x_device_id: Annotated[str, Header()] = ""
) -> dict[str, Any]:
    """A new trip of the simulator (tools/device_sim) starts in the past, so the one before it has to go."""
    cab = await service.authenticate(session, x_device_id, _cab_key(request))
    if cab is None:
        raise FleetError(401, "invalid_device_key")
    erased = await service.erase_trip(session, cab)
    await session.commit()
    return {"ok": True, "erased": erased}


@router.get("/ota/download/{version}")
async def download_firmware(
    version: Annotated[str, Path(max_length=16, pattern=r"^[0-9.]+$")],
    request: Request,
    session: Session,
    x_device_id: Annotated[str, Header()] = "",
) -> Response:
    if await service.authenticate(session, x_device_id, _cab_key(request)) is None:
        await session.rollback()  # logged_in() takes a connection of its own: two at once drain the pool
        await logged_in(request)
    count = update(Firmware).where(Firmware.version == version).values(downloads=Firmware.downloads + 1)
    sha256 = await session.scalar(count.returning(Firmware.sha256))
    if sha256 is None:
        raise FleetError(404, "ota_release_not_found")
    await session.commit()
    if sha256 not in _image:
        image = await session.scalar(select(Firmware.image).where(Firmware.sha256 == sha256).limit(1))
        if image is None:  # replaced by another file at this moment
            raise FleetError(404, "ota_release_not_found")
        _image.clear()
        _image[sha256] = image
    headers = {
        "Content-Disposition": f'attachment; filename="cab_screen_v2_{version}.bin"',
        "X-Firmware-Version": version,
        "X-Firmware-SHA256": sha256,
    }
    return Response(_image[sha256], media_type="application/octet-stream", headers=headers)


# Login


class LoginForm(BaseModel):
    username: Text = Field(max_length=200)
    password: str = Field(max_length=1000)


@router.get("/auth/me")
async def me(request: Request, session: Session) -> dict[str, Any]:
    login = await auth.who(session, request.cookies.get(_cookie(request), ""))
    has_logins = login is not None or await session.scalar(select(Dispatcher.id).limit(1)) is not None
    return {
        "auth_enabled": True,
        "authenticated": login is not None,
        "user": login,
        # Nobody can log in yet: the page then tells how to make the first login.
        "has_logins": has_logins,
    }


@router.post("/auth/login", dependencies=[Depends(_own_page)])
async def log_in(form: LoginForm, request: Request, response: Response, session: Session) -> dict[str, Any]:
    failures: auth.Failures = request.app.state.failures
    address = request.client.host if request.client else ""
    if failures.too_many(address):
        raise FleetError(429, "too_many_attempts")
    failures.add(address)  # before the slow check, or many requests at once would all get through
    token = await auth.log_in(session, form.username, form.password)
    if token is None:
        raise FleetError(401, "invalid_credentials")
    await session.commit()
    failures.forget(address)
    seconds = int(auth.COOKIE_TTL.total_seconds())
    secure = _over_https(request)
    response.set_cookie(
        _cookie(request), token, max_age=seconds, httponly=True, samesite="lax", secure=secure
    )
    return {"ok": True, "user": form.username}


@router.post("/auth/logout", dependencies=[Depends(_own_page)])
async def log_out(request: Request, response: Response, session: Session) -> dict[str, bool]:
    name = _cookie(request)
    await auth.log_out(session, request.cookies.get(name, ""))
    await session.commit()
    response.delete_cookie(name, httponly=True, samesite="lax", secure=_over_https(request))
    return {"ok": True}


# Trucks and alarms


@panel.get("/fleet")
async def fleet(request: Request, session: Session) -> dict[str, Any]:
    settings = _settings(request)
    return await views.get_fleet(session) | {
        "fault_mode": _fault(request),
        # Every page warns until then: while the cabs are refused, a red alarm reaches nobody.
        "fault_until": int(request.app.state.fault[1] * 1000),
        "telegram_live": bool(settings.alarm_chat_id),
        "telegram_recent": [message_of(item, settings) for item in await views.get_messages(session)],
    }


@panel.get("/vehicles/{dev_id}")
async def vehicle(
    dev_id: Text,
    session: Session,
    hours: Annotated[int, _within(0, 8760)] = 0,
    limit: Annotated[int, _within(1, 500)] = 120,
) -> dict[str, Any]:
    detail = await views.get_vehicle(session, dev_id, hours, limit)
    if detail is None:
        raise FleetError(404, "vehicle_not_found")
    return detail


@panel.get("/alerts")
async def alerts(
    session: Session,
    limit: Annotated[int, _within(1, 200)] = 80,
    unreviewed: bool = False,
    reviewed: bool = False,
) -> dict[str, Any]:
    found = await views.get_alerts(session, limit, unreviewed=unreviewed, reviewed=reviewed)
    return {"alerts": [views.alert(item) for item in found]}


class Answer(BaseModel):
    label: str
    note: Text = ""


@panel.post("/alerts/{alert_id}/label")
async def label_alert(
    alert_id: Annotated[int, Path(ge=1, lt=2**63)], answer: Answer, login: Login, session: Session
) -> dict[str, Any]:
    alert = await service.label_alert(session, alert_id, answer.label, note=answer.note, actor=f"web:{login}")
    await session.commit()
    return {"ok": True, "alert": views.alert(alert)}


@panel.get("/stream")
async def stream(request: Request) -> StreamingResponse:
    """Server-Sent Events: the name of what has changed, the page then loads it."""
    pages: events.Pages = request.app.state.pages
    queue = pages.open()
    if queue is None:
        raise FleetError(503, "server_busy")
    sessions, token = request.app.state.sessions, request.cookies.get(_cookie(request), "")

    async def lines() -> AsyncIterator[str]:
        try:
            yield "event: connected\ndata: {}\n\n"
            while True:
                try:
                    event = await asyncio.wait_for(queue.get(), KEEPALIVE)
                except TimeoutError:
                    event = None
                try:
                    async with sessions() as session:
                        login = await auth.who(session, token)
                except SQLAlchemyError:
                    return  # without the database there is no news either; the page connects again by itself
                if login is None:
                    return  # logged out, or the session has ended
                yield f"event: {event}\ndata: {{}}\n\n" if event else ": keepalive\n\n"
        finally:
            pages.close(queue)

    return StreamingResponse(lines(), media_type="text/event-stream", headers={"X-Accel-Buffering": "no"})


# For engineers


class NewCab(BaseModel):
    dev_id: Text
    fleet_name: FleetName = ""
    label: Label = ""
    driver_phone: Text = ""


class CabChange(BaseModel):
    fleet_name: FleetName | None = None
    label: Label | None = None
    enabled: bool | None = None
    driver_phone: Text | None = None


@panel.get("/devices")
async def cabs(session: Session) -> dict[str, Any]:
    return {"devices": await views.get_cabs(session)}


@panel.post("/devices", status_code=201)
async def add_cab(new: NewCab, session: Session) -> dict[str, Any]:
    cab, key = await service.add_cab(
        session, new.dev_id, new.fleet_name or "Автопарк", new.label, new.driver_phone
    )
    await session.commit()
    return {"ok": True, "device": views.registered(cab), "device_key": key}


@panel.patch("/devices/{dev_id}")
async def change_cab(dev_id: Text, change: CabChange, session: Session) -> dict[str, Any]:
    cab = await service.change_cab(session, dev_id, **change.model_dump())
    await session.commit()
    return {"ok": True, "device": views.registered(cab)}


@panel.delete("/devices/{dev_id}")
async def delete_cab(dev_id: Text, session: Session) -> dict[str, Any]:
    await service.delete_cab(session, dev_id)
    await session.commit()
    return {"ok": True, "dev_id": dev_id}


@panel.post("/devices/{dev_id}/rotate-key")
async def rotate_key(dev_id: Text, session: Session) -> dict[str, Any]:
    cab, key = await service.rotate_key(session, dev_id)
    await session.commit()
    return {"ok": True, "device": views.registered(cab), "device_key": key}


@panel.post("/devices/{dev_id}/erase-locations")
async def erase_places(dev_id: Text, session: Session) -> dict[str, Any]:
    erased = await service.erase_places(session, dev_id)
    await session.commit()
    return {"ok": True, "dev_id": dev_id, "erased": erased}


class NewFirmware(BaseModel):
    version: Text
    notes: Text = ""
    sig: Text = ""
    activate: bool = False
    data_b64: str


@panel.get("/ota/releases")
async def firmware(session: Session) -> dict[str, Any]:
    query = select(Firmware).order_by(Firmware.active.desc(), Firmware.uploaded_at.desc())
    releases = [views.firmware(item) for item in await session.scalars(query)]
    return {"releases": releases, "active": next((item for item in releases if item["is_active"]), None)}


@panel.post("/ota/releases", status_code=201)
async def upload_firmware(new: NewFirmware, session: Session) -> dict[str, Any]:
    try:
        image = base64.b64decode(new.data_b64, validate=True)
    except ValueError:
        raise FleetError(400, "invalid_base64_firmware") from None
    saved = await service.save_firmware(
        session, new.version, image, notes=new.notes, sig=new.sig, active=new.activate
    )
    await session.commit()
    return {"ok": True, "release": views.firmware(saved)}


@panel.post("/ota/releases/{version}/activate")
async def offer_firmware(version: Text, session: Session) -> dict[str, Any]:
    active = await service.offer_firmware(session, version)
    await session.commit()
    return {"ok": True, "active": views.firmware(active)}


@panel.post("/ota/deactivate")
async def stop_firmware(session: Session) -> dict[str, Any]:
    await service.offer_firmware(session, None)
    await session.commit()
    return {"ok": True, "active": None}


@panel.get("/export/ml")
async def export_alarms(
    session: Session,
    format: Literal["csv", "jsonl"] = "csv",  # noqa: A002
    labeled_only: bool = True,
) -> Response:
    rows = await export.get_rows(session, labeled_only=labeled_only)
    write, media_type = (
        (export.to_csv, "text/csv") if format == "csv" else (export.to_jsonl, "application/x-ndjson")
    )
    name = f"wheelguard_alarms_{'labeled' if labeled_only else 'all'}.{format}"
    headers = {"Content-Disposition": f'attachment; filename="{name}"'}
    return Response(await asyncio.to_thread(write, rows), media_type=media_type, headers=headers)


class FaultMode(BaseModel):
    mode: Literal["normal", "http_500", "silent", "drop_ack"]


@panel.post("/admin/fault-mode")
async def set_fault_mode(new: FaultMode, request: Request, session: Session) -> dict[str, Any]:
    """How the server answers a cab, to test the queue of repeats in it. Ends by itself."""
    request.app.state.fault = (new.mode, time.time() + FAULT_TIME)
    await events.announce(session, events.FAULTS)
    await session.commit()
    return {"ok": True, "fault_mode": new.mode}


router.include_router(panel)
