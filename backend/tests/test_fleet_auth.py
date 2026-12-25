"""Who may open the dispatcher panel, and what a stranger or a foreign page gets."""

import asyncio
import re
import threading
from datetime import UTC, datetime, timedelta

import pytest
from fastapi.routing import iter_route_contexts
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select, update

from app import cli
from app.fleet import auth
from app.fleet.models import DispatcherSession
from tests.fleet_tools import LOGIN, PASSWORD

NEW_PASSWORD = "another-test-pass"
WRONG_PASSWORD = "wrong-test-pass"
# Every other address under /api needs a login.
OPEN = {
    ("POST", "/api/ingest"),
    ("POST", "/api/v1/ingest"),
    ("GET", "/api/ota/download/{version}"),
    ("POST", "/api/auth/login"),
    ("POST", "/api/auth/logout"),
    ("GET", "/api/auth/me"),
    ("POST", "/api/simulator/reset"),
}


def api_routes(app) -> set[tuple[str, str]]:
    routes = {
        (method, route.path)
        for route in iter_route_contexts(app.routes)
        if route.path.startswith("/api")
        for method in route.methods
    }
    assert routes > OPEN
    return routes


def address(path: str) -> str:
    return re.sub(r"{\w+}", "123", path)


def visitor(fleet, host: str = "203.0.113.10") -> AsyncClient:
    """Somebody without a login who comes from another address."""
    return AsyncClient(transport=ASGITransport(fleet.app, client=(host, 5000)), base_url="http://test")


async def log_in(client: AsyncClient, password: str = PASSWORD, login: str = LOGIN, **options):
    return await client.post("/api/auth/login", json={"username": login, "password": password}, **options)


async def is_logged_in(client: AsyncClient, **options) -> bool:
    me = (await client.get("/api/auth/me", **options)).json()["authenticated"]
    status = (await client.get("/api/fleet", **options)).status_code
    assert status == (200 if me else 401)
    return me


async def give_password(fleet, password: str) -> None:
    async with fleet.sessions() as session:
        await auth.set_password(session, LOGIN, password)
        await session.commit()


async def remove_dispatcher(fleet) -> None:
    await cli.run(cli.parse(["dispatcher", "remove", LOGIN]))


# Passwords and tokens


def test_password_hash_matches_only_its_password():
    stored = auth.hash_password(PASSWORD, iterations=1000)
    assert PASSWORD not in stored
    assert auth.check_password(PASSWORD, stored)
    for wrong in (WRONG_PASSWORD, "", PASSWORD + " ", PASSWORD.upper()):
        assert not auth.check_password(wrong, stored)
    assert auth.hash_password(PASSWORD, iterations=1000) != stored  # the salt is new every time


def test_password_hash_is_slow_enough():
    # OWASP asks for this many iterations of PBKDF2 with SHA-256.
    assert auth.hash_password(PASSWORD).startswith("pbkdf2_sha256$600000$")


@pytest.mark.parametrize(
    ("login", "password"),
    [(LOGIN, "x" * 9), (LOGIN, "x" * 1001), (" ", PASSWORD), ("x" * 65, PASSWORD), ("a\nb", PASSWORD)],
)
async def test_unusable_login_or_password_is_refused(sessions, login, password):
    async with sessions() as session:
        with pytest.raises(auth.AuthError):
            await auth.set_password(session, login, password)


async def test_database_holds_only_a_hash_of_the_token(fleet):
    answer = await log_in(fleet.stranger)
    assert answer.json() == {"ok": True, "user": LOGIN}
    token = fleet.stranger.cookies["dispatcher"]
    assert token not in answer.text
    async with fleet.sessions() as session:
        stored = set(await session.scalars(select(DispatcherSession.token_hash)))
    assert auth.sha256(token) in stored and token not in stored
    # A copy of the database opens nothing.
    for value in stored:
        assert not await is_logged_in(fleet.stranger, headers={"Cookie": f"dispatcher={value}"})
    assert await is_logged_in(fleet.stranger)


# Unknown logins


async def test_answer_does_not_tell_which_logins_exist(fleet, monkeypatch):
    checked, check = [], auth.check_password

    def spy(password: str, stored: str) -> bool:
        checked.append((int(stored.split("$")[1]), threading.current_thread() is threading.main_thread()))
        return check(password, stored)

    monkeypatch.setattr(auth, "check_password", spy)
    known = await log_in(fleet.stranger, WRONG_PASSWORD)
    unknown = await log_in(fleet.stranger, WRONG_PASSWORD, "nobody")
    assert (known.status_code, known.json()) == (401, {"error": "invalid_credentials"})
    assert (unknown.status_code, unknown.json()) == (known.status_code, known.json())
    assert "set-cookie" not in known.headers and "set-cookie" not in unknown.headers
    # The same work for both (the tests give their dispatcher fewer iterations), and in another thread:
    # in the main one it would stop the whole server.
    assert checked == [(1000, False), (auth.ITERATIONS, False)]


async def test_unreadable_login_is_refused_without_repeating_the_password(fleet):
    for body in (
        rb'{"username": "dispatcher", "password": "\ud800-secret"}',
        rb'{"username": "\ud800", "password": "my-secret"}',
        b'{"username": "dispatcher", "password": ["my-secret"]}',
        b'{"username": "dispatcher", "password": "my-secret',
        b'"my-secret"',
    ):
        answer = await fleet.stranger.post(
            "/api/auth/login", content=body, headers={"Content-Type": "application/json"}
        )
        assert answer.status_code in (400, 422), body
        assert "secret" not in answer.text


# The end of a session


async def test_session_ends_at_its_time_and_is_cleaned_up(fleet):
    assert await is_logged_in(fleet.client)
    async with fleet.sessions() as session:
        await session.execute(update(DispatcherSession).values(expires_at=datetime.now(UTC)))
        await session.commit()
    assert not await is_logged_in(fleet.client)

    assert (await log_in(fleet.stranger)).status_code == 200
    async with fleet.sessions() as session:
        [left] = await session.scalars(select(DispatcherSession))
    assert left.token_hash == auth.sha256(fleet.stranger.cookies["dispatcher"])
    assert timedelta(hours=11, minutes=59) < left.expires_at - datetime.now(UTC) <= timedelta(hours=12)


async def test_session_in_use_does_not_end(fleet):
    """The panel stays open on a wall for days, and a login that ends by itself would hide the alarms."""
    for left, expected in ((timedelta(minutes=5), 12), (timedelta(hours=11, minutes=30), 11.5)):
        async with fleet.sessions() as session:
            await session.execute(update(DispatcherSession).values(expires_at=datetime.now(UTC) + left))
            await session.commit()
        assert await is_logged_in(fleet.client)
        async with fleet.sessions() as session:
            until = await session.scalar(select(DispatcherSession.expires_at))
        assert abs((until - datetime.now(UTC)) / timedelta(hours=1) - expected) < 0.02


async def test_logout_ends_the_session_on_the_server(fleet):
    await log_in(fleet.stranger)
    cookie = {"Cookie": f"dispatcher={fleet.stranger.cookies['dispatcher']}"}
    answer = await fleet.stranger.post("/api/auth/logout")
    assert answer.status_code == 200 and "Max-Age=0" in answer.headers["set-cookie"]
    # Made-up cookies neither bring the session back nor end somebody else's.
    for made_up in ("made.up", "", "' OR 1=1 --", "x" * 4000):
        headers = {"Cookie": f"dispatcher={made_up}"}
        assert (await fleet.stranger.post("/api/auth/logout", headers=headers)).status_code == 200
    assert not await is_logged_in(fleet.stranger, headers=cookie)
    assert await is_logged_in(fleet.client)


@pytest.mark.parametrize("change", [lambda fleet: give_password(fleet, NEW_PASSWORD), remove_dispatcher])
async def test_new_password_or_removal_ends_sessions(fleet, change):
    await log_in(fleet.stranger)
    await change(fleet)
    assert not await is_logged_in(fleet.client)
    assert not await is_logged_in(fleet.stranger)
    assert (await log_in(fleet.stranger)).status_code == 401


async def test_new_password_opens_the_panel(fleet):
    await give_password(fleet, NEW_PASSWORD)
    assert (await log_in(fleet.stranger, NEW_PASSWORD, f" {LOGIN} ")).status_code == 200
    assert await is_logged_in(fleet.stranger)


@pytest.mark.parametrize("change", [lambda fleet: give_password(fleet, NEW_PASSWORD), remove_dispatcher])
async def test_old_password_opens_nothing_when_it_changes_during_the_check(fleet, monkeypatch, change):
    loop, check = asyncio.get_running_loop(), auth.check_password

    def check_and_change(password: str, stored: str) -> bool:
        asyncio.run_coroutine_threadsafe(change(fleet), loop).result(10)
        return check(password, stored)

    monkeypatch.setattr(auth, "check_password", check_and_change)
    assert (await log_in(fleet.stranger)).status_code == 401
    async with fleet.sessions() as session:
        assert not list(await session.scalars(select(DispatcherSession)))


async def test_slow_check_does_not_hold_a_database_connection(fleet, monkeypatch):
    held = []
    async with fleet.sessions() as session:
        monkeypatch.setattr(auth, "check_password", lambda *_: held.append(session.in_transaction()))
        assert await auth.log_in(session, LOGIN, PASSWORD) is None
    assert held == [False]


# Failed attempts


async def test_attempts_are_limited_by_address(fleet, monkeypatch):
    async with visitor(fleet) as guesser, visitor(fleet, "198.51.100.22") as other:
        # All at once: the limit must hold before the slow checks have ended.
        answers = await asyncio.gather(*(log_in(guesser, WRONG_PASSWORD) for _ in range(15)))
        assert sorted(answer.status_code for answer in answers) == [401] * 10 + [429] * 5
        refused = await log_in(guesser)  # even with the right password
        assert (refused.status_code, refused.json()) == (429, {"error": "too_many_attempts"})
        assert (await log_in(other)).status_code == 200
        monkeypatch.setattr(auth, "FAILURES_WINDOW", 0)  # as if the minute has passed
        assert (await log_in(guesser)).status_code == 200


async def test_successful_login_forgets_earlier_mistakes(fleet):
    for _ in range(2):
        for _ in range(9):
            assert (await log_in(fleet.stranger, WRONG_PASSWORD)).status_code == 401
        assert (await log_in(fleet.stranger)).status_code == 200


def test_neighbouring_ipv6_addresses_count_as_one():
    failures = auth.Failures()
    for n in range(auth.MAX_FAILURES):
        failures.add(f"2001:db8:0:1::{n:x}")
        failures.add(f"::ffff:192.0.2.{n}")
    assert failures.too_many("2001:db8:0:1:ffff::1")
    assert failures.too_many("2001:db8:0:2::1")  # the same customer
    assert not failures.too_many("2001:db8:1::1")
    assert not failures.too_many("192.0.2.1")
    failures.forget("2001:db8:0:1::")
    assert not failures.too_many("2001:db8:0:1::1")


def test_failures_take_a_limited_amount_of_memory():
    failures = auth.Failures()
    for n in range(auth.MAX_ADDRESSES + 500):
        failures.add(f"10.0.{n // 256}.{n % 256}")
        failures.add(f"made up {n}")
    assert len(failures._times) == auth.MAX_ADDRESSES
    for _ in range(auth.MAX_FAILURES):
        failures.add("192.0.2.1")
    assert failures.too_many("192.0.2.1")


# Cookies


@pytest.mark.parametrize(
    ("panel_url", "name", "secure"),
    [("http://panel.localhost", "dispatcher", False), ("https://panel.test", "__Host-dispatcher", True)],
)
async def test_cookie_flags_follow_the_address_of_the_server(fleet, panel_url, name, secure):
    fleet.settings.panel_url = panel_url
    for answer, age in (
        (await log_in(fleet.stranger), "max-age=2592000"),
        (await fleet.stranger.post("/api/auth/logout"), "max-age=0"),
    ):
        [cookie] = answer.headers.get_list("set-cookie")
        pair, *flags = cookie.split("; ")
        flags = {flag.lower() for flag in flags if not flag.lower().startswith("expires=")}
        assert pair.startswith(f"{name}=")
        assert flags == {age, "path=/", "httponly", "samesite=lax"} | ({"secure"} if secure else set())


async def test_cookie_of_a_neighbouring_site_does_not_replace_the_session(fleet):
    """Over https no other site of the same domain can set a cookie with the prefix __Host-."""
    fleet.settings.panel_url = "https://panel.test"
    token = (await log_in(fleet.stranger)).cookies["__Host-dispatcher"]
    for cookie, known in (
        (f"dispatcher=foreign; __Host-dispatcher={token}; lang=uk", True),
        (f"__Host-dispatcher={token}; dispatcher=foreign", True),
        (f"dispatcher={token}", False),
        ("__Host-dispatcher=foreign", False),
        ("lang=uk", False),
    ):
        assert await is_logged_in(fleet.stranger, headers={"Cookie": cookie}) is known, cookie


@pytest.mark.parametrize("damage", ["é{}", "{}é", "{}x", '"{}', "{}\x80"])
async def test_damaged_cookie_means_not_logged_in(fleet, damage):
    headers = {"Cookie": f"dispatcher={damage.format('test-session')}".encode("latin-1")}
    assert not await is_logged_in(fleet.stranger, headers=headers)
    for method, path, body, status in (
        ("GET", "/api/stream", None, 401),
        ("POST", "/api/devices", {"dev_id": "CAB_NEW"}, 401),
        ("POST", "/api/auth/logout", None, 200),
        ("POST", "/api/auth/login", {"username": LOGIN, "password": PASSWORD}, 200),
    ):
        answer = await fleet.stranger.request(method, path, json=body, headers=headers)
        assert answer.status_code == status, path


# Strangers and foreign pages


async def test_every_address_of_the_panel_needs_a_login(fleet):
    for method, path in sorted(api_routes(fleet.app) - OPEN):
        async with asyncio.timeout(5):  # an open stream would never end
            answer = await fleet.stranger.request(method, address(path))
        assert (answer.status_code, answer.json()) == (401, {"error": "authentication_required"}), path


async def test_open_addresses_give_nothing_to_a_stranger(fleet):
    for method, path, status in (
        ("POST", "/api/ingest", 401),
        ("POST", "/api/v1/ingest", 401),
        ("GET", "/api/ota/download/3.1.0", 401),
        ("POST", "/api/simulator/reset", 401),
    ):
        assert (await fleet.stranger.request(method, path, json={})).status_code == status, path
    me = (await fleet.stranger.get("/api/auth/me")).json()
    assert me == {"auth_enabled": True, "authenticated": False, "user": None, "has_logins": True}


async def test_large_body_of_a_stranger_is_not_read(fleet):
    read = []

    async def body():
        read.append(True)
        yield b"{}"

    headers = {"Content-Type": "application/json"}
    answer = await fleet.stranger.post("/api/ota/releases", content=body(), headers=headers)
    assert (answer.status_code, read) == (401, [])


FOREIGN = [
    {"Sec-Fetch-Site": "cross-site"},
    {"Sec-Fetch-Site": "same-site"},
    {"Sec-Fetch-Site": "cross-site", "Origin": "http://test"},
    # Browsers leave Sec-Fetch-Site out over plain http, and old ones do it always.
    {"Origin": "http://foreign.test"},
    {"Origin": "http://test:3000"},
    {"Origin": "null"},
    {"Origin": "http://["},
]


@pytest.mark.parametrize("headers", FOREIGN)
async def test_foreign_page_cannot_change_anything(fleet, headers):
    from_cabs_and_programs = {route for route in OPEN if "ingest" in route[1] or "simulator" in route[1]}
    for method, path in sorted(api_routes(fleet.app) - from_cabs_and_programs):
        if method != "GET":
            answer = await fleet.client.request(method, address(path), headers=headers)
            assert (answer.status_code, answer.json()) == (403, {"error": "csrf_rejected"}), path
    assert await is_logged_in(fleet.client)


@pytest.mark.parametrize(
    "headers",
    [
        {},
        {"Sec-Fetch-Site": "same-origin", "Origin": "http://test"},
        {"Sec-Fetch-Site": "none"},
        {"Origin": "http://test"},
    ],
)
async def test_own_page_can_log_in_and_change_things(fleet, headers):
    assert (await log_in(fleet.stranger, headers=headers)).status_code == 200
    assert (await fleet.stranger.post("/api/ota/deactivate", headers=headers)).status_code == 200
    assert (await fleet.stranger.post("/api/auth/logout", headers=headers)).status_code == 200
