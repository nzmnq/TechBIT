from datetime import datetime
from enum import StrEnum

from sqlalchemy import BigInteger, String, func
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base, text_enum


class Role(StrEnum):
    ADMIN = "admin"  # publishes and reviews
    AUTHOR = "author"  # suggests articles, an admin publishes them
    PENDING = "pending"  # asked for access
    BLOCKED = "blocked"


class User(Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(200))
    role: Mapped[Role] = mapped_column(text_enum(Role, "role"), default=Role.PENDING)
    telegram_id: Mapped[int | None] = mapped_column(BigInteger, unique=True)
    # Id from TEAM_MEMBERS on the site; without it articles are signed by the team.
    site_author: Mapped[str | None] = mapped_column(String(50))
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())

    @property
    def is_admin(self) -> bool:
        return self.role is Role.ADMIN
