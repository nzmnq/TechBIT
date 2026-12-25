from sqlalchemy import ForeignKey, false
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base


class ChatState(Base):
    """What the bot expects from a person next. Kept in the database so restarts lose nothing."""

    __tablename__ = "telegram_chat_states"

    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    # New messages are added to this draft.
    open_draft_id: Mapped[int | None] = mapped_column(ForeignKey("drafts.id", ondelete="SET NULL"))
    # The next text message becomes the title of this draft.
    title_draft_id: Mapped[int | None] = mapped_column(ForeignKey("drafts.id", ondelete="SET NULL"))
    # The next text message becomes the name of a new webhook.
    naming_webhook: Mapped[bool] = mapped_column(default=False, server_default=false())
