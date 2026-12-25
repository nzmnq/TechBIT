import uuid
from datetime import date, datetime
from enum import StrEnum

from sqlalchemy import BigInteger, ForeignKey, Index, String, Text, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.articles.types import BlockKind
from app.db import Base, text_enum
from app.hooks.models import Webhook
from app.users.models import User


class Status(StrEnum):
    COLLECTING = "collecting"  # the author is still adding text and media
    REVIEW = "review"  # waits for an admin
    PUBLISHING = "publishing"  # an admin pressed the button, the worker takes it
    PUBLISHED = "published"
    FAILED = "failed"  # publishing did not finish, see Draft.error
    DELETED = "deleted"


class MediaState(StrEnum):
    PENDING = "pending"  # not downloaded or not converted yet
    READY = "ready"
    FAILED = "failed"  # left out of the article, see Block.media_error


class Draft(Base):
    __tablename__ = "drafts"

    id: Mapped[int] = mapped_column(primary_key=True)
    status: Mapped[Status] = mapped_column(text_enum(Status, "status"), default=Status.COLLECTING, index=True)
    author_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    webhook_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("webhooks.id", ondelete="SET NULL"))
    # Signature chosen by a webhook call; otherwise it comes from the author or the webhook.
    byline: Mapped[str | None] = mapped_column(String(80))
    category: Mapped[str] = mapped_column(String(60), default="Новини")
    # Replaces the title taken from the first line.
    title: Mapped[str | None] = mapped_column(String(200))
    slug: Mapped[str | None] = mapped_column(String(100), unique=True)
    published_on: Mapped[date | None]
    error: Mapped[str | None] = mapped_column(Text)
    # This draft began with a file that came while that one was open, and the author has not said yet
    # whether the file belongs there. In a deleted draft: everything was added to that one.
    asks_draft_id: Mapped[int | None] = mapped_column(ForeignKey("drafts.id", ondelete="SET NULL"))
    # When set and due, the Telegram cards of this draft must be redrawn.
    card_due_at: Mapped[datetime | None] = mapped_column(index=True)
    # Move the author's card below the newest message instead of editing it in place.
    card_resend: Mapped[bool] = mapped_column(default=False)
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(server_default=func.now(), onupdate=func.now())

    author: Mapped[User | None] = relationship(lazy="selectin")
    webhook: Mapped[Webhook | None] = relationship(lazy="selectin")
    blocks: Mapped[list["Block"]] = relationship(
        lazy="selectin",
        order_by="(Block.position, Block.id)",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )
    cards: Mapped[list["DraftCard"]] = relationship(
        lazy="selectin", cascade="all, delete-orphan", passive_deletes=True
    )


class Block(Base):
    """One piece of a draft: a text or a media file, in article order."""

    __tablename__ = "draft_blocks"
    __table_args__ = (Index("ix_draft_blocks_telegram", "telegram_chat_id", "telegram_message_id"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    draft_id: Mapped[int] = mapped_column(ForeignKey("drafts.id", ondelete="CASCADE"), index=True)
    position: Mapped[int]
    kind: Mapped[BlockKind] = mapped_column(text_enum(BlockKind, "kind"))
    # Markdown for a text block, plain caption for media.
    text: Mapped[str] = mapped_column(Text, default="")
    # The text is the second half of the previous one (Telegram splits long messages).
    continues: Mapped[bool] = mapped_column(default=False)
    # Media of one album share it and are shown together.
    album: Mapped[str | None] = mapped_column(String(64))

    telegram_chat_id: Mapped[int | None] = mapped_column(BigInteger)
    telegram_message_id: Mapped[int | None] = mapped_column(BigInteger)

    # Media only. Paths are relative to Settings.media_dir.
    media_state: Mapped[MediaState | None] = mapped_column(text_enum(MediaState, "media_state"), index=True)
    media_error: Mapped[str | None] = mapped_column(Text)
    # Counted before the work starts: a file that kills the process must not be taken forever.
    media_attempts: Mapped[int] = mapped_column(default=0, server_default="0")
    telegram_file_id: Mapped[str | None] = mapped_column(String(255))
    file_name: Mapped[str | None] = mapped_column(String(255))
    source_path: Mapped[str | None] = mapped_column(String(255))
    file_path: Mapped[str | None] = mapped_column(String(255))
    poster_path: Mapped[str | None] = mapped_column(String(255))
    width: Mapped[int | None]
    height: Mapped[int | None]


class DraftCard(Base):
    """The Telegram message that shows a draft and its buttons in one chat."""

    __tablename__ = "draft_cards"

    draft_id: Mapped[int] = mapped_column(ForeignKey("drafts.id", ondelete="CASCADE"), primary_key=True)
    chat_id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=False)
    # 0 when the person asked for the card again: the next one is a new message.
    message_id: Mapped[int] = mapped_column(BigInteger)
    # Which picture of the page the message shows. Empty when the card is only text.
    picture: Mapped[str | None] = mapped_column(String(64))


class DraftEvent(Base):
    """Who did what with a draft and when."""

    __tablename__ = "draft_events"

    id: Mapped[int] = mapped_column(primary_key=True)
    draft_id: Mapped[int] = mapped_column(ForeignKey("drafts.id", ondelete="CASCADE"), index=True)
    user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    action: Mapped[str] = mapped_column(String(40))
    details: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())
