"""What the two servers have in common: the panel (app/panel.py) and the webhooks (app/main.py)."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException, Request
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import create_async_engine

from app.config import Settings
from app.db import make_sessions


@asynccontextmanager
async def database(app: FastAPI, settings: Settings) -> AsyncIterator[None]:
    """Gives the requests their settings and sessions."""
    engine = create_async_engine(settings.database_url, pool_pre_ping=True, hide_parameters=True)
    app.state.settings = settings
    app.state.sessions = make_sessions(engine)
    try:
        yield
    finally:
        await engine.dispose()


async def health(request: Request) -> dict[str, str]:
    try:
        async with request.app.state.sessions() as session:
            await session.execute(text("SELECT 1"))
    except SQLAlchemyError:
        raise HTTPException(503, "База даних не відповідає.") from None
    return {"status": "ok"}
