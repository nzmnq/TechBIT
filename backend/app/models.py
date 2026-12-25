"""Imports every model so that Alembic and SQLAlchemy see the whole schema."""

from app.articles.models import Block, Draft, DraftCard, DraftEvent
from app.db import Base
from app.fleet.models import (
    Cab,
    CabAlert,
    CabHitch,
    CabRecord,
    Dispatcher,
    DispatcherSession,
    Firmware,
)
from app.hooks.models import Webhook
from app.telegram.models import ChatState
from app.users.models import User

__all__ = [
    "Base",
    "Block",
    "Cab",
    "CabAlert",
    "CabHitch",
    "CabRecord",
    "ChatState",
    "Dispatcher",
    "DispatcherSession",
    "Draft",
    "DraftCard",
    "DraftEvent",
    "Firmware",
    "User",
    "Webhook",
]
