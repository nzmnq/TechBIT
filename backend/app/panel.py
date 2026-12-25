"""The server of the dispatcher panel and of the screens in cabs: uvicorn app.panel:app.

Apart from the webhooks (app/main.py), so that neither of them stops the other. Only one copy may run:
the queue of cabs and the count of failed logins are in its memory.
"""

import asyncio
import logging
from collections import defaultdict
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager
from functools import partial

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, RedirectResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.config import Settings, get_settings
from app.db import Sessions
from app.fleet import auth, events, service
from app.fleet import router as fleet
from app.fleet.http import Guard, panel_files
from app.fleet.router import Crowd
from app.fleet.service import FleetError
from app.web import database, health

logger = logging.getLogger(__name__)

CLEANING_PAUSE = 24 * 3600
RETRY_PAUSE = 300

# Answers that the framework gives by itself.
ERRORS = {400: "invalid_json", 404: "not_found", 405: "method_not_allowed"}


async def on_http_error(_: Request, error: StarletteHTTPException) -> JSONResponse:
    code = ERRORS.get(error.status_code, error.detail)
    return JSONResponse({"error": code}, error.status_code, error.headers)


async def on_fleet_error(_: Request, error: FleetError) -> JSONResponse:
    return JSONResponse({"error": str(error)}, error.status)


async def on_wrong_field(_: Request, error: RequestValidationError) -> JSONResponse:
    wrong = error.errors()
    if wrong[0]["type"] == "json_invalid":
        return JSONResponse({"error": "invalid_json"}, 400)
    # Without the value: it can be a password.
    fields = ", ".join(str(part["loc"][-1]) for part in wrong)
    return JSONResponse({"error": f"invalid_request: {fields}"}, 422)


async def repeat(name: str, work: Callable[[], Awaitable[None]], pause: float) -> None:
    """Runs a background task again and again: an error must not end it unnoticed until the next restart."""
    while True:
        wait = pause
        try:
            await work()
        except Exception:
            logger.exception("%s: failed, trying again in %s s", name, RETRY_PAUSE)
            wait = RETRY_PAUSE
        await asyncio.sleep(wait)


async def erase_old_places(sessions: Sessions, days: int) -> None:
    async with sessions() as session:
        erased = await service.erase_old_places(session, days)
        await session.commit()
    if erased:
        logger.info("Places older than %s days erased: %s", days, erased)


async def to_panel() -> RedirectResponse:
    return RedirectResponse("/panel/")


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or get_settings()

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        async with database(app, settings):
            app.state.pages = events.Pages()
            app.state.turns = defaultdict(asyncio.Lock)
            app.state.ingest = Crowd()
            app.state.failures = auth.Failures()
            app.state.fault = ("normal", 0.0)
            listen = partial(app.state.pages.listen, settings.database_url)
            tasks = [asyncio.create_task(repeat("Live updates", listen, 0))]
            if settings.place_days:
                erase = partial(erase_old_places, app.state.sessions, settings.place_days)
                tasks.append(asyncio.create_task(repeat("Erasing old places", erase, CLEANING_PAUSE)))
            try:
                yield
            finally:
                for task in tasks:
                    task.cancel()
                await asyncio.gather(*tasks, return_exceptions=True)

    app = FastAPI(title="WheelGuard", lifespan=lifespan, openapi_url=None)
    app.add_exception_handler(StarletteHTTPException, on_http_error)
    app.add_exception_handler(FleetError, on_fleet_error)
    app.add_exception_handler(RequestValidationError, on_wrong_field)
    app.add_middleware(Guard)
    app.add_api_route("/health", health)
    # "/panel" too: the redirect of StaticFiles names the scheme and the host that are behind the proxy.
    for path in ("/", "/panel"):
        app.add_api_route(path, to_panel)
    app.include_router(fleet.router)
    app.mount("/panel", panel_files)
    return app


app = create_app()
