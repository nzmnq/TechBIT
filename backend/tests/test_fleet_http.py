"""Rules for all requests to the panel, and what the application starts and stops by itself."""

import asyncio
import json
import logging
from datetime import UTC, datetime, timedelta

import pytest
import uvicorn
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select
from sqlalchemy.exc import OperationalError

from app import panel
from app.fleet import events, http, service, views
from app.fleet.models import CabRecord
from app.panel import create_app
from tests.fleet_tools import CAB, LOGIN, PASSWORD, record, run_fleet

LOGIN_PATH, FIRMWARE_PATH = "/api/auth/login", "/api/ota/releases"
JSON = {"Content-Type": "application/json"}
CREDENTIALS = json.dumps({"username": LOGIN, "password": PASSWORD}).encode()


@pytest.fixture
async def server(fleet):
    """The application of `fleet` behind a real server on a free port."""
    config = uvicorn.Config(fleet.app, port=0, lifespan="off", log_config=None, timeout_graceful_shutdown=1)
    server = uvicorn.Server(config)
    task = asyncio.create_task(server.serve())
    await until(lambda: server.started)
    yield server
    server.should_exit = True
    await task


def port(server: uvicorn.Server) -> int:
    return server.servers[0].sockets[0].getsockname()[1]


async def until(condition) -> None:
    for _ in range(300):
        if condition():
            return
        await asyncio.sleep(0.01)
    raise AssertionError("it has not happened in 3 seconds")


async def ask(server: uvicorn.Server, start_line: bytes, rest: bytes = b"") -> bytes:
    """Sends bytes as they are: an ordinary client would tidy up the address first."""
    reader, writer = await asyncio.open_connection("127.0.0.1", port(server))
    writer.write(start_line + b" HTTP/1.1\r\nHost: test\r\nConnection: close\r\n" + rest + b"\r\n")
    try:
        async with asyncio.timeout(3):
            return await reader.read()
    finally:
        writer.close()


class Endless:
    """A body without Content-Length that counts what the server has taken from it."""

    taken = 0

    async def __aiter__(self):
        while self.taken < 20 * 1024 * 1024:
            self.taken += 4096
            yield b" " * 4096


# Headers and pages


def assert_protected(response) -> None:
    headers = response.headers
    assert "script-src 'self'" in headers["content-security-policy"]
    assert "frame-ancestors 'none'" in headers["content-security-policy"]
    assert headers["x-content-type-options"] == "nosniff"
    assert headers["x-frame-options"] == "DENY"
    assert headers["referrer-policy"] == "strict-origin-when-cross-origin"


@pytest.mark.parametrize(
    ("method", "path", "status", "cache"),
    [
        ("GET", "/", 307, "no-cache"),
        ("GET", "/panel/", 200, "no-cache"),
        ("GET", "/panel/app.js", 200, "no-cache"),
        ("GET", "/panel/missing.js", 404, "no-cache"),
        ("POST", "/panel/", 405, "no-cache"),
        ("GET", "/api/auth/me", 200, "no-store"),
        ("GET", "/api/fleet", 401, "no-store"),
        ("GET", "/api/missing", 404, "no-store"),
        ("GET", "/api/ingest", 405, "no-store"),
        ("GET", f"/api/ota/download/{'1' * 17}", 422, "no-store"),
    ],
)
async def test_every_answer_has_security_headers(fleet, method, path, status, cache):
    response = await fleet.stranger.request(method, path)
    assert (response.status_code, response.headers["cache-control"]) == (status, cache)
    assert_protected(response)
    if status >= 400:
        assert list(response.json()) == ["error"]


async def test_failure_inside_the_server_has_the_same_headers_and_no_details(fleet, monkeypatch, caplog):
    async def broken(_):
        raise RuntimeError("secret detail")

    monkeypatch.setattr(views, "get_fleet", broken)
    transport = ASGITransport(fleet.app, raise_app_exceptions=False)
    async with AsyncClient(
        transport=transport, base_url="http://test", cookies=fleet.client.cookies
    ) as client:
        response = await client.get("/api/fleet")
    assert (response.status_code, response.json()) == (500, {"error": "internal_error"})
    assert_protected(response)
    with pytest.raises(RuntimeError):  # the server still gets the exception, to log it
        await fleet.client.get("/api/fleet")


async def test_unchanged_file_is_not_sent_again(fleet):
    first = await fleet.stranger.get("/panel/styles.css")
    again = await fleet.stranger.get("/panel/styles.css", headers={"If-None-Match": first.headers["etag"]})
    assert (again.status_code, again.content) == (304, b"")
    assert_protected(again)


async def test_all_files_of_the_panel_have_types_that_browsers_accept(fleet):
    types = {
        ".html": "text/html; charset=utf-8",
        ".js": "text/javascript; charset=utf-8",
        ".css": "text/css; charset=utf-8",
        ".svg": "image/svg+xml",
        ".woff2": "font/woff2",
    }
    files = [path for path in http.WEB_DIR.rglob("*") if path.suffix in types]
    assert {path.suffix for path in files} == set(types)
    for path in files:
        response = await fleet.stranger.get(f"/panel/{path.relative_to(http.WEB_DIR)}")
        assert (response.status_code, response.headers["content-type"]) == (200, types[path.suffix]), path
        assert response.content == path.read_bytes()


async def test_short_addresses_lead_to_the_panel(fleet):
    for path in ("/", "/panel"):
        response = await fleet.stranger.get(path)
        # Without a host: behind a proxy the server knows neither the real one nor https.
        assert (response.status_code, response.headers["location"]) == (307, "/panel/")


async def test_description_of_the_api_is_not_public(fleet):
    for path in ("/docs", "/redoc", "/openapi.json"):
        assert (await fleet.stranger.get(path)).status_code == 404


async def test_no_file_outside_the_panel_can_be_read(server):
    assert (await ask(server, b"GET /panel/fonts/../index.html")).startswith(b"HTTP/1.1 200 ")
    for path in (
        b"/panel/../http.py",
        b"/panel/%2e%2e/http.py",
        b"/panel/..%2fhttp.py",
        b"/panel/..%5chttp.py",
        b"/panel/fonts/../../http.py",
        b"/panel//etc/passwd",
        b"/panel/%2fetc/passwd",
        b"/panel/%00",
        b"/panel/" + b"a" * 300,
    ):
        answer = await ask(server, b"GET " + path)
        assert answer.startswith(b"HTTP/1.1 404 ") and answer.endswith(b'{"error":"not_found"}'), path


# Bodies


async def test_body_that_is_too_large_is_refused(fleet):
    fits = CREDENTIALS.ljust(http.MAX_BODY)
    assert (await fleet.stranger.post(LOGIN_PATH, content=fits, headers=JSON)).status_code == 200
    for path in (LOGIN_PATH, "/api/ingest"):
        headers = JSON | {"X-Device-Key": fleet.keys[CAB]}
        endless = Endless()
        for body in (fits + b" ", endless):
            response = await fleet.stranger.post(path, content=body, headers=headers)
            assert (response.status_code, response.json()) == (413, {"error": "payload_too_large"}), path
        assert endless.taken <= http.MAX_BODY + 4096
        announced = Endless()
        headers["Content-Length"] = str(http.MAX_BODY + 1)
        response = await fleet.stranger.post(path, content=announced, headers=headers)
        assert (response.status_code, announced.taken) == (413, 0)  # refused before anything is read


async def test_only_a_dispatcher_can_send_a_large_body(fleet):
    for client, headers, status in (
        (fleet.stranger, {}, 401),
        (fleet.client, {"Sec-Fetch-Site": "cross-site"}, 403),
    ):
        body = Endless()
        response = await client.post(FIRMWARE_PATH, content=body, headers=JSON | headers)
        assert (response.status_code, body.taken) == (status, 0)
        assert_protected(response)

    body = json.dumps({"version": "3.1.0", "data_b64": "6QAA" * 30_000}).encode()
    assert len(body) > http.MAX_BODY
    assert (await fleet.client.post(FIRMWARE_PATH, content=body, headers=JSON)).status_code == 201
    for body in (bytes(http.MAX_FIRMWARE_BODY + 1), Endless()):
        response = await fleet.client.post(FIRMWARE_PATH, content=body, headers=JSON)
        assert (response.status_code, response.json()) == (413, {"error": "payload_too_large"})


async def test_answer_arrives_although_the_body_was_not_read(server):
    body = bytes(4 * 1024 * 1024)
    async with AsyncClient(base_url=f"http://127.0.0.1:{port(server)}") as client:
        for path, status in ((LOGIN_PATH, 413), (FIRMWARE_PATH, 401), ("/api/ingest", 401)):
            assert (await client.post(path, content=body, headers=JSON)).status_code == status, path


async def test_slow_request_is_dropped_at_the_deadline(fleet, server, monkeypatch):
    monkeypatch.setattr(http, "READ_TIMEOUT", 0.3)
    head = f"Host: test\r\nX-Device-Key: {fleet.keys[CAB]}\r\nContent-Length: 5000\r\n\r\n"
    for path in (LOGIN_PATH, "/api/ingest"):
        reader, writer = await asyncio.open_connection("127.0.0.1", port(server))
        writer.write(f"POST {path} HTTP/1.1\r\n{head}".encode())
        answer = asyncio.create_task(reader.read())  # ends when the server closes the connection
        async with asyncio.timeout(1):
            while not answer.done():  # a byte now and then does not move the deadline
                writer.write(b" ")
                await asyncio.sleep(0.05)
        writer.close()
        assert (await answer).startswith(b"HTTP/1.1 408 "), path
        assert (await answer).endswith(b'{"error":"request_timeout"}'), path


async def test_cab_that_loses_its_signal_is_not_an_error_of_the_server(fleet, server, caplog):
    head = f"Host: test\r\nX-Device-Key: {fleet.keys[CAB]}\r\nContent-Length: 5000\r\n\r\n"
    for path in (LOGIN_PATH, "/api/ingest"):
        _, writer = await asyncio.open_connection("127.0.0.1", port(server))
        writer.write(f"POST {path} HTTP/1.1\r\n{head}{{".encode())
        await until(lambda: server.server_state.tasks)
        writer.transport.abort()
        await until(lambda: not server.server_state.tasks)
    assert [item for item in caplog.records if item.levelno >= logging.ERROR] == []


async def test_live_stream_outlives_the_deadline_and_ends_with_its_page(fleet, server, monkeypatch, caplog):
    monkeypatch.setattr(http, "READ_TIMEOUT", 0.2)
    cookie = "Host: test\r\nCookie: dispatcher=test-session\r\n"
    # The second page promises a body that never comes: the stream has begun, so it is too late to refuse.
    for rest in ("", "Content-Length: 9\r\n"):
        reader, writer = await asyncio.open_connection("127.0.0.1", port(server))
        writer.write(f"GET /api/stream HTTP/1.1\r\n{cookie}{rest}\r\n".encode())
        async with asyncio.timeout(2):
            await reader.readuntil(b"event: connected")
            await asyncio.sleep(0.3)
            fleet.app.state.pages.tell(events.FLEET)
            await reader.readuntil(b"event: fleet_update")
        writer.close()
        await until(lambda: not server.server_state.tasks)
    assert [item for item in caplog.records if item.levelno >= logging.ERROR] == []


# Requests that make no sense


@pytest.mark.parametrize("path", [LOGIN_PATH, "/api/ingest"])
@pytest.mark.parametrize(
    "body",
    [b"{", b"[" * 60_000, b'{"a":' * 10_000, b'{"username":' + b"9" * 5000 + b"}", b'{"username":"\xff"}'],
    ids=["broken", "deep list", "deep object", "long number", "not utf-8"],
)
async def test_unreadable_json_gets_an_ordinary_answer(fleet, path, body):
    headers = JSON | {"X-Device-Key": fleet.keys[CAB]}
    response = await fleet.stranger.post(path, content=body, headers=headers)
    assert (response.status_code, response.json()) == (400, {"error": "invalid_json"})


@pytest.mark.parametrize(
    ("body", "fields"),
    [
        (b"", "body"),
        (b"[]", "body"),
        (b"{}", "username, password"),
        (rb'{"username":"\ud800","password":"x"}', "username"),
        (b'{"username":"a","password":{"text":"my-secret-pass"}}', "password"),
        (b'{"username":"a","password":"' + b"my-secret-pass" * 100 + b'"}', "password"),
    ],
)
async def test_wrong_field_is_named_without_its_value(fleet, body, fields):
    response = await fleet.stranger.post(LOGIN_PATH, content=body, headers=JSON)
    assert (response.status_code, response.json()) == (422, {"error": f"invalid_request: {fields}"})


async def test_address_that_cannot_be_read_does_not_break_the_server(server):
    for start_line in (b"GET http://[", b"GET /\0", b"GET /\xd0"):
        assert (await ask(server, start_line)).startswith(b"HTTP/1.1 400 "), start_line
    assert (await ask(server, b"GET /health")).startswith(b"HTTP/1.1 200 ")


# Background work


async def place_of_the_only_record(sessions) -> float | None:
    async with sessions() as session:
        return (await session.scalars(select(CabRecord))).one().lat


async def test_old_places_are_erased_when_the_server_starts(sessions, settings):
    long_ago = datetime.now(UTC) - timedelta(days=settings.place_days + 1)
    async with run_fleet(sessions, settings.model_copy(update={"place_days": 0})) as fleet:
        await fleet.add()
        await fleet.send(record(ts=long_ago))
    assert await place_of_the_only_record(sessions) is not None

    app = create_app(settings)
    async with app.router.lifespan_context(app):
        for _ in range(300):
            if await place_of_the_only_record(sessions) is None:
                break
            await asyncio.sleep(0.01)
    assert await place_of_the_only_record(sessions) is None


async def test_cleaning_repeats_after_a_database_error_and_can_be_turned_off(
    sessions, settings, monkeypatch, caplog
):
    asked = []

    async def erase(_, days):
        asked.append(days)
        if len(asked) == 1:
            raise OperationalError("UPDATE", {}, Exception("the database is restarting"))
        return 0

    monkeypatch.setattr(service, "erase_old_places", erase)
    monkeypatch.setattr(panel, "RETRY_PAUSE", 0.01)
    monkeypatch.setattr(panel, "CLEANING_PAUSE", 0.01)

    app = create_app(settings.model_copy(update={"place_days": 0}))
    async with app.router.lifespan_context(app):
        await asyncio.sleep(0.1)
    assert asked == []

    app = create_app(settings.model_copy(update={"place_days": 30}))
    async with app.router.lifespan_context(app):
        await until(lambda: len(asked) >= 3)  # the failed one, the repeated one and the next day
    assert set(asked) == {30}
    assert "Erasing old places: failed" in caplog.text

    done = len(asked)
    await asyncio.sleep(0.05)
    assert len(asked) == done  # it stops together with the server


async def test_live_updates_start_again_after_an_unexpected_error(settings, monkeypatch, caplog):
    starts = []

    async def listen(_, url):
        starts.append(url)
        if len(starts) == 1:
            raise RuntimeError("something new")
        await asyncio.Event().wait()

    monkeypatch.setattr(events.Pages, "listen", listen)
    monkeypatch.setattr(panel, "RETRY_PAUSE", 0.01)
    app = create_app(settings.model_copy(update={"place_days": 0}))
    async with app.router.lifespan_context(app):
        await until(lambda: len(starts) == 2)
    assert "Live updates: failed" in caplog.text
