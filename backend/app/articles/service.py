"""Business rules for drafts. Every change goes through here, whoever asks: bot, webhook or panel.

Functions change the session and leave the commit to the caller.
"""

from datetime import UTC, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.articles.models import Block, BlockKind, Draft, DraftEvent, MediaState, Status
from app.hooks.models import Webhook
from app.users.models import User

MAX_BLOCKS = 100
MAX_TITLE = 120
# Messages of one album arrive separately; wait for the rest before drawing the card.
CARD_DELAY = timedelta(seconds=1.2)


class DraftError(Exception):
    """A refusal with a text that can be shown to the person."""


def now() -> datetime:
    return datetime.now(UTC)


def touch(draft: Draft, *, resend: bool = False) -> None:
    """Ask the bot to redraw the cards of this draft."""
    draft.card_due_at = now() + (CARD_DELAY if resend else timedelta())
    if resend:
        draft.card_resend = True


def log(
    session: AsyncSession, draft: Draft, action: str, actor: User | None = None, details: str | None = None
) -> None:
    user_id = actor.id if actor else None
    session.add(DraftEvent(draft_id=draft.id, user_id=user_id, action=action, details=details))


async def get(session: AsyncSession, draft_id: int, *, lock: bool = False) -> Draft:
    query = select(Draft).where(Draft.id == draft_id)
    if lock:
        query = query.with_for_update().execution_options(populate_existing=True)
    draft = await session.scalar(query)
    if draft is None:
        raise DraftError("Такої чернетки немає.")
    return draft


async def create(
    session: AsyncSession,
    *,
    author: User | None = None,
    webhook: Webhook | None = None,
    byline: str | None = None,
    category: str | None = None,
) -> Draft:
    draft = Draft(
        author=author, webhook=webhook, byline=byline, status=Status.COLLECTING, blocks=[], cards=[]
    )
    if category:
        draft.category = category
    session.add(draft)
    await session.flush()
    log(session, draft, "created", author)
    return draft


def _require(draft: Draft, *allowed: Status) -> None:
    if draft.status in allowed:
        return
    raise DraftError(
        {
            Status.COLLECTING: "Чернетка ще збирається.",
            Status.REVIEW: "Чернетка вже на перевірці.",
            Status.PUBLISHING: "Стаття саме публікується.",
            Status.PUBLISHED: "Стаття вже на сайті.",
            Status.FAILED: "Публікація зупинилася з помилкою.",
            Status.DELETED: "Чернетку вже видалено.",
        }[draft.status]
    )


def _require_editor(draft: Draft, actor: User) -> None:
    if not actor.is_admin and draft.author_id != actor.id:
        raise DraftError("Це не ваша чернетка.")


def _require_admin(actor: User) -> None:
    if not actor.is_admin:
        raise DraftError("Це може лише адміністратор.")


def _append(draft: Draft, block: Block) -> Block:
    _require(draft, Status.COLLECTING)
    if len(draft.blocks) >= MAX_BLOCKS:
        raise DraftError(f"У статті може бути до {MAX_BLOCKS} частин.")
    if block.position is None:
        block.position = max((b.position for b in draft.blocks), default=0) + 10
    draft.blocks.append(block)
    touch(draft, resend=True)
    return block


def add_text(
    draft: Draft,
    markdown: str,
    *,
    album: str | None = None,
    continues: bool = False,
    telegram: tuple[int, int] | None = None,
) -> Block:
    """`telegram` is (chat_id, message_id): it lets an edited message update its block."""
    chat_id, message_id = telegram or (None, None)
    return _append(
        draft,
        Block(
            kind=BlockKind.TEXT,
            text=markdown,
            album=album,
            continues=continues,
            telegram_chat_id=chat_id,
            telegram_message_id=message_id,
        ),
    )


def add_media(
    draft: Draft,
    kind: BlockKind,
    *,
    caption: str = "",
    album: str | None = None,
    telegram: tuple[int, int] | None = None,
    telegram_file_id: str | None = None,
    source_path: str | None = None,
    file_name: str | None = None,
) -> Block:
    """The file itself comes later: the worker downloads and converts blocks in the pending state."""
    chat_id, message_id = telegram or (None, None)
    # The caption of an album may be the article text: keep the whole album above it.
    text = next((b for b in draft.blocks if album and b.album == album and b.kind is BlockKind.TEXT), None)
    return _append(
        draft,
        Block(
            kind=kind,
            text=caption,
            album=album,
            position=text.position - 1 if text else None,
            continues=False,
            media_state=MediaState.PENDING,
            telegram_chat_id=chat_id,
            telegram_message_id=message_id,
            telegram_file_id=telegram_file_id,
            source_path=source_path,
            file_name=file_name[:255] if file_name else None,
        ),
    )


async def edit_text(session: AsyncSession, chat_id: int, message_id: int, markdown: str) -> Draft | None:
    """Apply an edited Telegram message. None: the message is not part of any draft."""
    block = await session.scalar(
        select(Block)
        .where(Block.telegram_chat_id == chat_id, Block.telegram_message_id == message_id)
        # A photo with the article text in its caption gives two blocks: the text one is edited.
        .order_by((Block.kind == BlockKind.TEXT).desc(), Block.id)
        .limit(1)
    )
    if block is None:
        return None
    draft = await get(session, block.draft_id, lock=True)
    _require(draft, Status.COLLECTING)
    block.text = markdown
    touch(draft)
    return draft


async def remove_last(session: AsyncSession, draft: Draft, actor: User) -> None:
    _require(draft, Status.COLLECTING)
    _require_editor(draft, actor)
    if not draft.blocks:
        raise DraftError("Чернетка порожня.")
    last = max(draft.blocks, key=lambda block: block.id)
    draft.blocks.remove(last)
    log(session, draft, "block_removed", actor, last.kind)
    touch(draft)


async def set_title(session: AsyncSession, draft: Draft, title: str, actor: User) -> None:
    _require(draft, Status.COLLECTING, Status.REVIEW)
    _require_editor(draft, actor)
    if draft.status is Status.REVIEW:
        _require_admin(actor)
    title = " ".join(title.split())
    if not title:
        raise DraftError("Заголовок порожній.")
    if len(title) > MAX_TITLE:
        raise DraftError(f"Заголовок довший за {MAX_TITLE} символів: зараз {len(title)}.")
    draft.title = title
    log(session, draft, "title_changed", actor, title)
    touch(draft, resend=draft.status is Status.COLLECTING)


def media_pending(draft: Draft) -> bool:
    return any(block.media_state is MediaState.PENDING for block in draft.blocks)


async def submit(session: AsyncSession, draft: Draft, actor: User | None = None) -> None:
    """Send to review. Webhooks submit without an actor."""
    _require(draft, Status.COLLECTING)
    if actor:
        _require_editor(draft, actor)
    draft.status = Status.REVIEW
    log(session, draft, "submitted", actor)
    touch(draft)


async def approve(session: AsyncSession, draft: Draft, actor: User) -> None:
    """The admin's button is the permission to publish. The worker does the rest."""
    _require_admin(actor)
    _require(draft, Status.COLLECTING, Status.REVIEW, Status.FAILED)
    if media_pending(draft):
        raise DraftError("Фото чи відео ще обробляються, спробуйте за хвилину.")
    draft.status = Status.PUBLISHING
    draft.error = None
    log(session, draft, "approved", actor)
    touch(draft)


async def delete(session: AsyncSession, draft: Draft, actor: User) -> None:
    _require(draft, Status.COLLECTING, Status.REVIEW)
    _require_editor(draft, actor)
    draft.status = Status.DELETED
    log(session, draft, "deleted", actor)
    touch(draft)


async def reopen(session: AsyncSession, draft: Draft, actor: User) -> None:
    """Back to a draft after the page has been taken off the site. The address stays reserved."""
    _require_admin(actor)
    _require(draft, Status.PUBLISHED, Status.FAILED)
    draft.status = Status.COLLECTING if draft.author_id else Status.REVIEW
    draft.error = None
    log(session, draft, "reopened", actor)
    touch(draft)


async def mark_published(session: AsyncSession, draft: Draft) -> None:
    _require(draft, Status.PUBLISHING)
    draft.status = Status.PUBLISHED
    log(session, draft, "published", details=draft.slug)
    touch(draft)


async def mark_failed(session: AsyncSession, draft: Draft, error: str) -> None:
    _require(draft, Status.PUBLISHING)
    draft.status = Status.FAILED
    draft.error = error
    log(session, draft, "failed", details=error)
    touch(draft)
