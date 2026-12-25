import asyncio
import gc
import logging
import socket
from contextlib import asynccontextmanager

import psycopg
import pytest
import uvicorn
from httpx import AsyncClient

from app.config import get_settings
from app.fleet import events, router, service
from app.fleet.packets import validate_ingest_batch
from tests.fleet_tools import CAB, alarm, record


@pytest.fixture
async def browser(fleet):
    """A logged-in client of a real server: ASGITransport would wait for the end of a stream."""
    options = {"lifespan": "off", "ws": "none", "log_config": None, "timeout_graceful_shutdown": 1}
    server = uvicorn.Server(uvicorn.Config(fleet.app, **options))
    with socket.create_server(("127.0.0.1", 0)) as listener:
        address = f"http://127.0.0.1:{listener.getsockname()[1]}"
        running = asyncio.create_task(server.serve([listener]))
        async with AsyncClient(base_url=address, cookies={"dispatcher": "test-session"}) as client:
            await settle(fleet.app.state.pages)
            yield client
        server.should_exit = True
        await running


async def execute(query: str) -> None:
    """Runs a query on a connection of its own, like another process."""
    address = get_settings().database_url.set(drivername="postgresql").render_as_string(hide_password=False)
    async with await psycopg.AsyncConnection.connect(address, autocommit=True) as connection:
        await connection.execute(query)


async def notify(event: str) -> None:
    await execute(f"NOTIFY fleet, '{event}'")


async def until(done) -> None:
    async with asyncio.timeout(5):
        while not done():  # noqa: ASYNC110
            await asyncio.sleep(0.01)


async def settle(pages: events.Pages) -> None:
    """Waits until the listener works and has passed on everything that was announced before."""
    page = pages.open()
    async with asyncio.timeout(5):
        await notify(events.FAULTS)
        await page.get()  # this event, or the one that every new connection of the listener begins with
        await notify(events.FIRMWARE)
        while await page.get() != events.FIRMWARE:
            pass
    pages.close(page)


async def next_event(lines) -> str | None:
    """None when the stream has ended."""
    async with asyncio.timeout(5):
        async for line in lines:
            if line.startswith("event: "):
                return line.removeprefix("event: ")
    return None


@asynccontextmanager
async def open_page(browser):
    async with browser.stream("GET", "/api/stream") as answer:
        assert answer.status_code == 200
        lines = answer.aiter_lines()
        assert await next_event(lines) == "connected"
        yield lines


async def take_record(session) -> None:
    batch = validate_ingest_batch({"v": 1, "dev": CAB, "fw": "3.0.0", "recs": [record()]})
    await service.take_batch(session, await service.get_cab(session, CAB), batch, telegram=False)


async def test_the_stream_begins_with_connected(browser):
    async with browser.stream("GET", "/api/stream") as answer:
        assert answer.headers["content-type"].startswith("text/event-stream")
        assert await anext(answer.aiter_text()) == "event: connected\ndata: {}\n\n"


async def test_an_ingest_reaches_the_page_only_after_the_commit(browser, fleet):
    async with open_page(browser) as lines:
        async with fleet.sessions() as session:
            await take_record(session)
            await notify(events.FAULTS)
            assert await next_event(lines) == events.FAULTS  # the ingest was earlier, but nobody sees it yet
            await session.commit()
        assert await next_event(lines) == events.FLEET


async def test_a_rolled_back_change_announces_nothing(browser, fleet):
    async with open_page(browser) as lines:
        async with fleet.sessions() as session:
            await take_record(session)
            await session.rollback()
        await notify(events.FAULTS)
        assert await next_event(lines) == events.FAULTS


async def test_every_open_page_gets_the_event(browser, fleet):
    async with open_page(browser) as first, open_page(browser) as second:
        await fleet.send(record())
        assert [await next_event(first), await next_event(second)] == [events.FLEET, events.FLEET]


async def test_an_event_of_another_process_arrives_and_an_unknown_one_does_not(browser, fleet):
    async with open_page(browser) as lines:
        await notify("made_up")
        await notify(events.CABS)
        assert await next_event(lines) == events.CABS


async def test_an_answer_given_in_the_bot_arrives(browser, fleet):
    await fleet.send(alarm("1-2"))
    [item] = await fleet.alerts()
    await settle(fleet.app.state.pages)
    async with open_page(browser) as lines:
        async with fleet.sessions() as session:
            await service.label_alert(session, item["id"], "bearing", actor="tg:mechanic")
            await session.commit()
        assert await next_event(lines) == events.LABEL


async def test_the_listener_survives_a_lost_connection_and_pages_load_what_they_missed(
    browser, fleet, monkeypatch
):
    monkeypatch.setattr(events, "RECONNECT_PAUSE", 0.05)
    async with open_page(browser) as lines:
        await execute(
            "SELECT pg_terminate_backend(pid) FROM pg_stat_activity"
            " WHERE datname = current_database() AND query = 'LISTEN fleet'"
        )
        assert await next_event(lines) == events.FLEET
        await notify(events.LABEL)
        assert await next_event(lines) == events.LABEL


async def test_after_logout_the_page_is_told_nothing_more(browser, fleet):
    async with open_page(browser) as lines:
        await fleet.client.post("/api/auth/logout")
        await notify(events.LABEL)
        assert await next_event(lines) is None


async def test_after_logout_the_stream_ends_also_when_nothing_happens(browser, fleet, monkeypatch):
    monkeypatch.setattr(router, "KEEPALIVE", 0.1)
    async with open_page(browser) as lines:
        await fleet.client.post("/api/auth/logout")
        assert await next_event(lines) is None


async def test_the_number_of_pages_is_limited_and_a_closed_page_frees_its_place(browser, fleet, monkeypatch):
    pages = fleet.app.state.pages
    async with open_page(browser):
        monkeypatch.setattr(events, "MAX_PAGES", 1)
        refused = await browser.get("/api/stream")
        assert (refused.status_code, refused.json()) == (503, {"error": "server_busy"})
    await until(lambda: pages.open() is not None)


async def test_a_client_that_left_before_the_first_event_takes_no_place(fleet, monkeypatch):
    monkeypatch.setattr(events, "MAX_PAGES", 1)
    scope = {
        "type": "http",
        "asgi": {"version": "3.0", "spec_version": "2.3"},  # as in uvicorn
        "method": "GET",
        "path": "/api/stream",
        "query_string": b"",
        "headers": [(b"cookie", b"dispatcher=test-session")],
    }
    began = asyncio.Event()

    async def receive():
        await began.wait()
        return {"type": "http.disconnect"}

    async def send(message):
        began.set()
        await asyncio.Event().wait()  # earlier data still waits in the connection

    await fleet.app(scope, receive, send)
    gc.collect()
    assert fleet.app.state.pages.open() is not None


async def test_a_slow_page_gets_every_event_once():
    pages = events.Pages()
    page = pages.open()
    for _ in range(1000):
        pages.tell(events.FLEET)
        pages.tell(events.LABEL)
    assert {await page.get(), await page.get()} == {events.FLEET, events.LABEL}
    with pytest.raises(TimeoutError):
        await asyncio.wait_for(page.get(), 0.01)
    pages.tell(events.FLEET)
    assert await page.get() == events.FLEET


async def test_a_refused_connection_is_logged_without_the_password_and_can_be_stopped(database, caplog):
    caplog.set_level(logging.DEBUG)
    address = get_settings().database_url.set(password="wrong secret+%41")
    listening = asyncio.create_task(events.Pages().listen(address))
    await until(lambda: "No live updates for the panel, trying again: OperationalError" in caplog.text)
    assert "wrong" not in caplog.text
    listening.cancel()
    await asyncio.wait([listening], timeout=5)
    assert listening.cancelled()


async def test_open_pages_learn_about_every_change_of_a_cab(browser, fleet):
    async with open_page(browser) as lines:
        for method, path in (
            ("PATCH", ""),
            ("POST", "/rotate-key"),
            ("POST", "/erase-locations"),
            ("DELETE", ""),
        ):
            await fleet.client.request(method, f"/api/devices/{CAB}{path}", json={"label": "MAN"})
            assert await next_event(lines) == events.CABS, path
