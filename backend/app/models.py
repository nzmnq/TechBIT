"""Imports every model so that Alembic and SQLAlchemy see the whole schema."""

from app.articles.models import Block, Draft, DraftCard, DraftEvent
from app.db import Base
from app.hooks.models import Webhook
from app.telegram.models import ChatState
from app.users.models import User

__all__ = ["Base", "Block", "ChatState", "Draft", "DraftCard", "DraftEvent", "User", "Webhook"]
