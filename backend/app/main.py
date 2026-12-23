import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from http import HTTPStatus

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import create_async_engine
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.config import Settings, get_settings
from app.db import make_sessions
from app.hooks import router as hooks

# Uvicorn sets up its loggers before it imports the app, so the filter stays.
# Requests go to the first one, rejected WebSocket connections to the second.
hide_token = hooks.HideToken()
for name in ("uvicorn.access", "uvicorn.error"):
    logging.getLogger(name).addFilter(hide_token)

# Answers that the framework gives by itself.
ERRORS = {404: hooks.NOT_FOUND, 405: "Ця адреса не приймає такий запит."}


async def on_http_error(_: Request, error: StarletteHTTPException) -> JSONResponse:
    detail = error.detail
    if detail == HTTPStatus(error.status_code).phrase:
        detail = ERRORS.get(error.status_code, detail)
    return JSONResponse({"detail": detail}, error.status_code, error.headers)


async def health(request: Request) -> dict[str, str]:
    try:
        async with request.app.state.sessions() as session:
            await session.execute(text("SELECT 1"))
    except SQLAlchemyError:
        raise HTTPException(503, "База даних не відповідає.") from None
    return {"status": "ok"}


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or get_settings()

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        engine = create_async_engine(settings.database_url, pool_pre_ping=True)
        app.state.settings = settings
        app.state.sessions = make_sessions(engine)
        try:
            yield
        finally:
            await engine.dispose()

    app = FastAPI(title="TechBIT", lifespan=lifespan, openapi_url=None)
    app.add_exception_handler(StarletteHTTPException, on_http_error)
    app.add_api_route("/health", health)
    app.include_router(hooks.router)
    return app


app = create_app()
