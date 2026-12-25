"""Business rules for drafts. Every change goes through here, whoever asks: bot, webhook or panel.

Functions change the session and leave the commit to the caller.
"""

import asyncio
from datetime import UTC, datetime, timedelta
from pathlib import Path

from sqlalchemy import and_, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.articles import media
from app.articles.models import Block, BlockKind, Draft, DraftEvent, MediaState, Status
from app.hooks.models import Webhook
from app.users.models import User

MAX_BLOCKS = 100
MAX_TITLE = 120
# The whole article is put together again for every card, on the thread that answers everyone.
MAX_DRAFT_TEXT = 200_000
# Files of all unpublished drafts of one author or one webhook.
MAX_STORED = 1024**3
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


def _require_answer(draft: Draft) -> None:
    if draft.asks_draft_id:
        raise DraftError(
            f"Спершу треба вибрати, чи це нова стаття, чи частина чернетки №{draft.asks_draft_id}."
        )


def require_length(length: int) -> None:
    if length > MAX_DRAFT_TEXT:
        raise DraftError(
            f"Тексту забагато: у статті може бути до {MAX_DRAFT_TEXT} символів, а вийшло б {length}. "
            "Розділіть матеріал на кілька статей."
        )


async def require_space(
    session: AsyncSession,
    media_dir: Path,
    *,
    author: User | None = None,
    webhook: Webhook | None = None,
    incoming: int = 0,
) -> None:
    """`incoming` is the size of new files in bytes. Counts what is on the disk, so nothing is missed."""
    if webhook:
        owner = Draft.webhook_id == webhook.id
    elif author:
        owner = Draft.author_id == author.id
    else:
        return
    unpublished = Draft.status.not_in((Status.PUBLISHED, Status.DELETED))
    draft_ids = list(await session.scalars(select(Draft.id).where(owner, unpublished)))
    stored = await asyncio.to_thread(media.stored_bytes, media_dir, draft_ids)
    if stored + incoming <= MAX_STORED:
        return
    limit = f"{MAX_STORED // 1024**3} ГБ"
    if webhook:
        raise DraftError(
            f"Файли неопублікованих дописів цього вебхука разом можуть займати до {limit}, "
            "і нові вже не поміщаються. Зачекайте, поки адміністратор опублікує або відхилить попередні."
        )
    raise DraftError(
        f"Файли ваших неопублікованих чернеток разом можуть займати до {limit}, і нові вже не поміщаються. "
        "Видаліть зайве або зачекайте, поки адміністратор розгляне надіслане."
    )


def _append(draft: Draft, block: Block) -> Block:
    _require(draft, Status.COLLECTING)
    if len(draft.blocks) >= MAX_BLOCKS:
        raise DraftError(f"У статті може бути до {MAX_BLOCKS} частин.")
    require_length(sum(len(b.text) for b in draft.blocks) + len(block.text))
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
    # The caption of an album may be the article text: keep the whole album above it. A text file sent
    # in the album is not a caption, it has a message of its own.
    same = [b for b in draft.blocks if album and b.album == album]
    captioned = {b.telegram_message_id for b in same if b.kind is not BlockKind.TEXT}
    text = next((b for b in same if b.kind is BlockKind.TEXT and b.telegram_message_id in captioned), None)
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


def _move(blocks: list[Block], source: Draft, target: Draft) -> list[str | None]:
    """To the end of another draft. Returns files to delete after the commit.

    A file lies in the folder of its draft and may be in work right now, so the worker gets it from
    Telegram once more, for the new draft.
    """
    files = [path for block in blocks for path in (block.file_path, block.poster_path)]
    for block in blocks:
        source.blocks.remove(block)
        block.position = None
        _append(target, block)
        if block.media_state in (MediaState.PENDING, MediaState.READY):
            block.media_state, block.media_attempts = MediaState.PENDING, 0
            block.file_path = block.poster_path = None
    if blocks:
        touch(source)
    return files


async def set_apart(
    session: AsyncSession, draft: Draft, blocks: list[Block]
) -> tuple[Draft, list[str | None]]:
    """A new draft for a file that may be another article. Its card asks the author about it.

    `blocks` came together with the file and go there too. The second result is files to delete after
    the commit.
    """
    new = await create(session, author=draft.author)
    new.asks_draft_id = draft.id
    return new, _move(blocks, draft, new)


def loose_media(draft: Draft) -> list[Block]:
    """Photos and videos after the last text: a file that comes next may be about them."""
    if draft.status is not Status.COLLECTING:
        return []
    texts = [number for number, block in enumerate(draft.blocks, 1) if block.kind is BlockKind.TEXT]
    return draft.blocks[max(texts, default=0) :]


async def keep_apart(session: AsyncSession, draft: Draft, actor: User) -> None:
    """One answer: this is an article of its own."""
    require_open(draft, actor)
    draft.asks_draft_id = None
    log(session, draft, "kept_apart", actor)
    touch(draft)


async def take_along(session: AsyncSession, draft: Draft, older: Draft, actor: User) -> list[str | None]:
    """The same answer, and the photos that came before the file belong to it too.

    Returns files to delete after the commit.
    """
    await keep_apart(session, draft, actor)
    came_after, loose = list(draft.blocks), loose_media(older)
    files = _move(loose, older, draft)
    for number, block in enumerate([*loose, *came_after], 1):
        block.position = number * 10
    draft.blocks.sort(key=lambda block: block.position)
    log(session, older, "media_taken", actor, str(draft.id))
    if not older.blocks and not older.title:
        await _give_way(session, older, draft)
    return files


async def join(session: AsyncSession, draft: Draft, actor: User) -> None:
    """The other answer: everything goes to the end of the older draft, in the order in which it came."""
    require_open(draft, actor)
    older = await get(session, draft.asks_draft_id, lock=True)
    if older.status is not Status.COLLECTING:
        raise DraftError(
            f"Чернетка №{older.id} вже не пишеться, тому додати до неї не можна. Виберіть нову статтю."
        )
    _move(list(draft.blocks), draft, older)
    log(session, draft, "joined", actor, str(older.id))
    await _give_way(session, draft, older)


async def _give_way(session: AsyncSession, draft: Draft, other: Draft) -> None:
    """Everything from this draft is in the other one now."""
    draft.status, draft.asks_draft_id = Status.DELETED, other.id
    touch(draft)
    # Another file may ask about the draft that is gone now.
    for later in await session.scalars(select(Draft).where(Draft.asks_draft_id == draft.id)):
        later.asks_draft_id = other.id
        touch(later)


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
    if len(markdown) > len(block.text):  # a shorter text is always welcome
        require_length(sum(len(b.text) for b in draft.blocks if b is not block) + len(markdown))
    block.text = markdown
    touch(draft)
    return draft


async def remove(session: AsyncSession, draft: Draft, actor: User, blocks: list[Block]) -> None:
    require_open(draft, actor)
    for block in blocks:
        draft.blocks.remove(block)
        log(session, draft, "block_removed", actor, block.kind)
    touch(draft)


async def remove_last(session: AsyncSession, draft: Draft, actor: User) -> Block:
    require_open(draft, actor)
    if not draft.blocks:
        raise DraftError("Чернетка порожня.")
    last = max(draft.blocks, key=lambda block: block.id)
    await remove(session, draft, actor, [last])
    return last


def require_open(draft: Draft, actor: User) -> None:
    """While the author is still writing, and only for those who may change the draft."""
    _require(draft, Status.COLLECTING)
    _require_editor(draft, actor)


async def swap_photos(session: AsyncSession, draft: Draft, actor: User, first: int, second: int) -> None:
    """Two photos change places. An album is a part of the place, a caption is a part of the photo."""
    require_open(draft, actor)
    for number, block in enumerate(draft.blocks, 1):  # photos of an album may have equal positions
        block.position = number * 10
    one, other = (block for block in draft.blocks if block.id in (first, second))
    one.position, other.position = other.position, one.position
    one.album, other.album = other.album, one.album
    draft.blocks.sort(key=lambda block: block.position)
    log(session, draft, "photos_swapped", actor, f"{first}, {second}")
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


async def unfinished(session: AsyncSession, user: User, limit: int = 10) -> list[Draft]:
    """Drafts that wait for something from this person, the newest first."""
    started = or_(Draft.blocks.any(), Draft.title.is_not(None))
    wanted = [and_(Draft.author_id == user.id, Draft.status == Status.COLLECTING, started)]
    waiting = Draft.status.in_((Status.REVIEW, Status.FAILED))
    wanted.append(waiting if user.is_admin else and_(Draft.author_id == user.id, waiting))
    query = select(Draft).where(or_(*wanted)).order_by(Draft.id.desc()).limit(limit)
    return list(await session.scalars(query))


async def published(session: AsyncSession, limit: int = 50) -> list[Draft]:
    """Articles that the bot has put on the site, the newest first."""
    query = select(Draft).where(Draft.status == Status.PUBLISHED).order_by(Draft.id.desc()).limit(limit)
    return list(await session.scalars(query))


def media_pending(draft: Draft) -> bool:
    return any(block.media_state is MediaState.PENDING for block in draft.blocks)


async def submit(session: AsyncSession, draft: Draft, actor: User | None = None) -> None:
    """Send to review. Webhooks submit without an actor."""
    _require(draft, Status.COLLECTING)
    if actor:
        _require_editor(draft, actor)
    _require_answer(draft)
    draft.status = Status.REVIEW
    log(session, draft, "submitted", actor)
    touch(draft)


async def approve(session: AsyncSession, draft: Draft, actor: User) -> None:
    """The admin's button is the permission to publish. The worker does the rest."""
    _require_admin(actor)
    _require(draft, Status.COLLECTING, Status.REVIEW, Status.FAILED)
    if draft.status is Status.COLLECTING and draft.author_id != actor.id:
        raise DraftError(
            "Автор ще може змінити цю чернетку. Надішліть її на перевірку, перегляньте й тоді опублікуйте."
        )
    _require_answer(draft)
    if media_pending(draft):
        raise DraftError("Фото чи відео ще обробляються, спробуйте за хвилину.")
    draft.status = Status.PUBLISHING
    draft.error = None
    log(session, draft, "approved", actor)
    touch(draft)


async def delete(session: AsyncSession, draft: Draft, actor: User) -> None:
    _require(draft, Status.COLLECTING, Status.REVIEW)
    _require_editor(draft, actor)
    draft.status, draft.asks_draft_id = Status.DELETED, None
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
