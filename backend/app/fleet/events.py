"""Tells open pages of the panel that something has changed, also when it changed in another process.

A change sends the name of the event through PostgreSQL, so it arrives together with the commit.
"""

import asyncio
import logging
from weakref import WeakSet

import psycopg
from sqlalchemy import URL, func, select
from sqlalchemy.ext.asyncio import AsyncSession

logger = logging.getLogger(__name__)

CHANNEL = "fleet"
RECONNECT_PAUSE = 5
MAX_PAGES = 100
# A database that vanished without a word is noticed in a minute; the system itself waits for two hours.
CONNECTION = {"connect_timeout": 10, "keepalives_idle": 30, "keepalives_interval": 10, "keepalives_count": 3}

FLEET, LABEL, CABS = "fleet_update", "alert_labeled", "devices_updated"
FIRMWARE, FAULTS = "ota_updated", "fault_mode"
EVENTS = {FLEET, LABEL, CABS, FIRMWARE, FAULTS}


async def announce(session: AsyncSession, event: str) -> None:
    await session.execute(select(func.pg_notify(CHANNEL, event)))


class Page:
    """Events that one open page has not taken yet. Each is kept once, so a slow page collects no queue."""

    def __init__(self) -> None:
        self._events: set[str] = set()
        self._any = asyncio.Event()

    def put(self, event: str) -> None:
        self._events.add(event)
        self._any.set()

    async def get(self) -> str:
        await self._any.wait()
        event = self._events.pop()
        if not self._events:
            self._any.clear()
        return event


class Pages:
    """The open pages of this process."""

    def __init__(self) -> None:
        # Weak: when the client leaves before the first event is sent, nobody calls close().
        self._pages: WeakSet[Page] = WeakSet()

    def open(self) -> Page | None:
        if len(self._pages) >= MAX_PAGES:
            return None
        page = Page()
        self._pages.add(page)
        return page

    def close(self, page: Page) -> None:
        self._pages.discard(page)

    def tell(self, event: str) -> None:
        for page in self._pages:
            page.put(event)

    async def listen(self, url: URL) -> None:
        address = url.translate_connect_args(username="user", database="dbname")
        while True:
            try:
                async with await psycopg.AsyncConnection.connect(
                    **address, **CONNECTION, autocommit=True
                ) as connection:
                    await connection.execute(f"LISTEN {CHANNEL}")
                    self.tell(FLEET)  # something may have changed while there was no connection
                    async for notice in connection.notifies():
                        # The name goes into the stream as it is, so nothing unknown gets there.
                        if notice.payload in EVENTS:
                            self.tell(notice.payload)
            except psycopg.Error as error:
                # Only the type: the text of an error can hold a part of the address.
                logger.warning("No live updates for the panel, trying again: %s", type(error).__name__)
            await asyncio.sleep(RECONNECT_PAUSE)
