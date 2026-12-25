"""A server with the dispatcher panel, a logged-in dispatcher and cabs that send records."""

import json
from contextlib import asynccontextmanager
from datetime import UTC, datetime, timedelta
from typing import Any

from httpx import ASGITransport, AsyncClient, Response

from app.fleet import auth, service
from app.fleet.models import Dispatcher, DispatcherSession
from app.panel import create_app

CAB = "CAB_A1B2C3"
LOGIN, PASSWORD = "dispatcher", "pilot-pass-2026"


def record(
    rec_id: str = "17-101",
    *,
    rec_type: str = "state",
    ts: str | datetime = "2026-12-20T12:00:00Z",
    tractor: str = "TR_001",
    trailer: str = "TL_042",
    unbound: bool = False,
    wheel: str = "",
    reason: str = "NORMAL",
    sev: int = 0,
    hot_temp: float = 44.5,
    kmh: int = 78,
    **extra: Any,
) -> dict[str, Any]:
    """One record as cab_screen_v2 sends it. `sev` and `hot_temp` belong to the wheel P3-L."""
    return {
        "id": rec_id,
        "t": ts if isinstance(ts, str) else ts.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "type": rec_type,
        "lat": 49.8412,
        "lon": 23.8124,
        "kmh": kmh,
        "vbus": 5.04,
        "tractor": tractor,
        "trailer": trailer,
        "unbound": unbound,
        "alarmId": 12 if sev >= 2 else 0,
        "wheel": wheel,
        "reason": reason,
        "wheels": [
            {"w": "T1-L", "c": 41.0, "vib": 0, "sev": 0},
            {"w": "T1-R", "c": 41.5, "vib": 0, "sev": 0},
            {"w": "P3-L", "c": hot_temp, "vib": 2 if sev >= 2 else 0, "sev": sev},
            {"w": "P3-R", "c": 43.0, "vib": 0, "sev": 0},
        ],
        **extra,
    }


def alarm(rec_id: str, **fields: Any) -> dict[str, Any]:
    """A red alarm: the brake of P3-L is locked."""
    red = {
        "rec_type": "alarm",
        "wheel": "P3-L",
        "reason": "TEMP_CRITICAL_BRAKE",
        "sev": 3,
        "hot_temp": 118.0,
    }
    return record(rec_id, **red | fields)


def start(rec_id: str, **fields: Any) -> dict[str, Any]:
    """The first record after power on: no clock, no place, no module heard yet, so both names are made up."""
    empty = {"ts": "1970-01-01T00:00:00Z", "tractor": "TR_F00", "trailer": "TL_100", "wheel": "OK", "kmh": 0}
    return record(rec_id, **empty | {"lat": 0.0, "lon": 0.0, "vbus": 5.05, "wheels": []} | fields)


class Fleet:
    """`client` is logged in, `stranger` is not."""

    def __init__(self, app, sessions, client: AsyncClient, stranger: AsyncClient) -> None:
        self.app, self.sessions, self.client, self.stranger = app, sessions, client, stranger
        self.settings = app.state.settings
        self.keys: dict[str, str] = {}

    async def add(self, dev_id: str = CAB, *, fleet_name="Львів-Транс", label="DAF XF", phone="") -> str:
        async with self.sessions() as session:
            _, key = await service.add_cab(session, dev_id, fleet_name, label, phone)
            await session.commit()
        self.keys[dev_id] = key
        return key

    async def post(self, body: Any, key: str | None = None, path: str = "/api/ingest") -> Response:
        """Any body, as bytes or JSON, with the key of the cab CAB unless another one is given."""
        data = body if isinstance(body, bytes) else json.dumps(body, ensure_ascii=False).encode()
        headers = {"X-Device-Key": self.keys[CAB] if key is None else key}
        return await self.stranger.post(path, content=data, headers=headers)

    async def send(self, *records: dict[str, Any], dev_id: str = CAB, fw: str = "3.0.0") -> dict[str, Any]:
        """Records from a cab that the server must take."""
        body = {"v": 1, "dev": dev_id, "fw": fw, "recs": list(records)}
        response = await self.post(body, self.keys[dev_id])
        assert response.status_code == 200, response.text
        return response.json()

    async def get(self, path: str) -> Any:
        response = await self.client.get(path)
        assert response.status_code == 200, response.text
        return response.json()

    async def truck(self, dev_id: str = CAB) -> dict[str, Any]:
        """The truck as the first page of the panel gets it."""
        vehicles = (await self.get("/api/fleet"))["vehicles"]
        return next(vehicle for vehicle in vehicles if vehicle["dev_id"] == dev_id)

    async def alerts(self) -> list[dict[str, Any]]:
        return (await self.get("/api/alerts"))["alerts"]


@asynccontextmanager
async def run_fleet(sessions, settings):
    app = create_app(settings)
    # Few iterations: the real number makes every login slow on purpose.
    person = Dispatcher(login=LOGIN, password_hash=auth.hash_password(PASSWORD, iterations=1000))
    async with sessions() as session:
        session.add(person)
        await session.flush()
        ends = datetime.now(UTC) + timedelta(hours=1)
        token_hash = auth.sha256("test-session")
        session.add(DispatcherSession(token_hash=token_hash, dispatcher_id=person.id, expires_at=ends))
        await session.commit()
    async with (
        app.router.lifespan_context(app),
        AsyncClient(
            transport=ASGITransport(app), base_url="http://test", cookies={"dispatcher": "test-session"}
        ) as client,
        AsyncClient(transport=ASGITransport(app), base_url="http://test") as stranger,
    ):
        yield Fleet(app, sessions, client, stranger)
