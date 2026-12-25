"""Logins of dispatchers and keys of cabs."""

import asyncio
import hashlib
import hmac
import ipaddress
import secrets
import time
from collections import deque
from datetime import UTC, datetime, timedelta

from sqlalchemy import delete, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.fleet.models import Dispatcher, DispatcherSession

SESSION_TTL = timedelta(hours=12)  # without use: an open page of the panel must not lose its alarms
RENEWAL = timedelta(hours=1)
COOKIE_TTL = timedelta(days=30)
MIN_PASSWORD, MAX_PASSWORD = 10, 1000
ITERATIONS = 600_000
MAX_FAILURES = 10
FAILURES_WINDOW = 60  # seconds
MAX_ADDRESSES = 2048


class AuthError(Exception):
    """A refusal with a text that can be shown to the person."""


def sha256(secret: str) -> str:
    return hashlib.sha256(secret.encode()).hexdigest()


def hash_password(password: str, salt: str | None = None, iterations: int = ITERATIONS) -> str:
    salt = salt or secrets.token_hex(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode(), bytes.fromhex(salt), iterations)
    return f"pbkdf2_sha256${iterations}${salt}${digest.hex()}"


# Checked for an unknown login, so that the time of the answer does not tell which logins exist.
# The digest is random and not counted, or every start of the bot and of the CLI would wait for it.
NOBODY = f"pbkdf2_sha256${ITERATIONS}${secrets.token_hex(16)}${secrets.token_hex(32)}"


def check_password(password: str, stored: str) -> bool:
    _, iterations, salt, _ = stored.split("$")
    return hmac.compare_digest(hash_password(password, salt, int(iterations)), stored)


def _source(address: str) -> str:
    """What the attempts are counted by. One IPv6 customer owns up to 2^80 addresses, so they count as one."""
    try:
        ip = ipaddress.ip_address(address)
    except ValueError:
        return ""
    if ip.version == 6 and ip.ipv4_mapped is None:
        return f"{int(ip) >> 80:x}::/48"
    return str(getattr(ip, "ipv4_mapped", ip))


class Failures:
    """Failed logins of the last minute by address. In memory: the API is a single process."""

    def __init__(self) -> None:
        self._times: dict[str, deque[float]] = {}

    def _recent(self, address: str) -> deque[float]:
        times = self._times.get(address, deque())
        while times and times[0] < time.monotonic() - FAILURES_WINDOW:
            times.popleft()
        if not times:
            self._times.pop(address, None)
        return times

    def too_many(self, address: str) -> bool:
        return len(self._recent(_source(address))) >= MAX_FAILURES

    def add(self, address: str) -> None:
        address = _source(address)
        times = self._recent(address)
        if address not in self._times and len(self._times) >= MAX_ADDRESSES:
            for known in list(self._times):
                self._recent(known)
            while len(self._times) >= MAX_ADDRESSES:
                self._times.pop(next(iter(self._times)))
        self._times[address] = times
        times.append(time.monotonic())

    def forget(self, address: str) -> None:
        self._times.pop(_source(address), None)


async def set_password(session: AsyncSession, login: str, password: str) -> bool:
    """Creates a dispatcher or gives a new password to the existing one. Returns True for a new one."""
    login = login.strip()
    if not 0 < len(login) <= 64 or not login.isprintable():
        raise AuthError("Логін має бути від 1 до 64 знаків.")
    if len(password) < MIN_PASSWORD:
        raise AuthError(f"Пароль закороткий: потрібно щонайменше {MIN_PASSWORD} знаків.")
    if len(password) > MAX_PASSWORD:
        raise AuthError(f"Пароль задовгий: можна до {MAX_PASSWORD} знаків.")
    person = await session.scalar(select(Dispatcher).where(Dispatcher.login == login).with_for_update())
    created = person is None
    if person is None:
        person = Dispatcher(login=login)
        session.add(person)
    else:
        await session.execute(delete(DispatcherSession).where(DispatcherSession.dispatcher_id == person.id))
    person.password_hash = await asyncio.to_thread(hash_password, password)
    return created


async def log_in(session: AsyncSession, login: str, password: str) -> str | None:
    """A new session token, or None for a wrong login or password."""
    query = select(Dispatcher.id, Dispatcher.password_hash).where(Dispatcher.login == login.strip())
    person = (await session.execute(query)).one_or_none()
    # Gives the connection back for the time of the slow check, or a few logins at once would leave
    # none for the cabs.
    await session.commit()
    known = person.password_hash if person else NOBODY
    if not await asyncio.to_thread(check_password, password, known) or person is None:
        return None
    # Again, now with a lock: the password could be changed or the person removed during the check.
    same = select(Dispatcher.id).where(Dispatcher.id == person.id, Dispatcher.password_hash == known)
    if await session.scalar(same.with_for_update(read=True)) is None:
        return None
    now = datetime.now(UTC)
    await session.execute(delete(DispatcherSession).where(DispatcherSession.expires_at < now))
    token = secrets.token_urlsafe(32)
    session.add(
        DispatcherSession(token_hash=sha256(token), dispatcher_id=person.id, expires_at=now + SESSION_TTL)
    )
    return token


async def who(session: AsyncSession, token: str) -> str | None:
    """The login behind a session token. A session in use does not end. Commits when it was prolonged."""
    if not token:
        return None
    now, own = datetime.now(UTC), DispatcherSession.token_hash == sha256(token)
    query = select(Dispatcher.login, DispatcherSession.expires_at).join(
        DispatcherSession, DispatcherSession.dispatcher_id == Dispatcher.id
    )
    found = (await session.execute(query.where(own, DispatcherSession.expires_at > now))).one_or_none()
    if found is None:
        return None
    if found.expires_at < now + SESSION_TTL - RENEWAL:
        await session.execute(update(DispatcherSession).where(own).values(expires_at=now + SESSION_TTL))
        await session.commit()
    return found.login


async def log_out(session: AsyncSession, token: str) -> None:
    await session.execute(delete(DispatcherSession).where(DispatcherSession.token_hash == sha256(token)))
