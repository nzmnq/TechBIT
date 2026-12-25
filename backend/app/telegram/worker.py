"""Slow work next to the chat: files, publishing and cards. All state is in the database."""

import asyncio
import logging
from collections.abc import Awaitable, Callable
from datetime import datetime, timedelta
from pathlib import Path

from aiogram import Bot
from aiogram.enums import ParseMode
from aiogram.exceptions import (
    TelegramAPIError,
    TelegramBadRequest,
    TelegramForbiddenError,
    TelegramNetworkError,
    TelegramRetryAfter,
    TelegramServerError,
)
from aiogram.types import InputMediaPhoto
from aiohttp import ClientError
from sqlalchemy import or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.articles import media, publishing, service
from app.articles.assemble import assemble
from app.articles.media import Converted, MediaError, SlowMedia
from app.articles.models import Block, Draft, DraftCard, MediaState, Status
from app.articles.publishing import Publisher
from app.articles.service import DraftError
from app.config import Settings
from app.db import Sessions
from app.telegram import alarms, cards
from app.telegram.cards import Card
from app.telegram.picture import Page
from app.users.models import Role, User

logger = logging.getLogger(__name__)

TICK = 1.0
# Pauses between attempts to get a file from Telegram.
DOWNLOAD_PAUSES = (2, 5, 15)
DOWNLOAD_TIMEOUT = 120
NETWORK_PAUSE = 10
BROKEN_CARD_PAUSE = 60
MAX_ATTEMPTS = 2

NOT_DOWNLOADED = "не вдалося отримати файл з Telegram, надішліть його ще раз"
NOT_CONVERTED = "не вдалося обробити файл"
GAVE_UP = (
    "обробка цього файлу двічі обірвалася, тому більше не пробуватиму. "
    "Зменште його або збережіть в іншому форматі й надішліть ще раз"
)
NOT_TRIED = (
    "попередній такий файл цієї чернетки оброблявся надто довго, тому цей пропущено. "
    "Якщо він потрібен, надішліть його ще раз"
)


class Worker:
    def __init__(self, bot: Bot, sessions: Sessions, settings: Settings, publisher: Publisher | None) -> None:
        self.bot = bot
        self.sessions = sessions
        self.settings = settings
        self.publisher = publisher

    async def run(self) -> None:
        async with asyncio.TaskGroup() as group:
            for step in (self.convert_next, self.publish_waiting, self.draw_due_cards, self.send_alarm):
                group.create_task(self._repeat(step))

    async def _repeat(self, step: Callable[[], Awaitable[bool]]) -> None:
        """`step` returns True when there may be more work right now."""
        while True:
            try:
                more = await step()
            except Exception:
                logger.exception("Worker step %s failed", step.__name__)
                more = False
            if not more:
                await asyncio.sleep(TICK)

    async def send_alarm(self) -> bool:
        return await alarms.send_next(self.bot, self.sessions, self.settings)

    # Media

    async def convert_next(self) -> bool:
        block, may_try = await self._take()
        if block is None:
            return False
        converted, error, too_slow = None, None, False
        source = self._source_of(block)
        try:
            if not may_try:
                raise MediaError(GAVE_UP)
            if not block.source_path:
                await self._require_space(block)
                await self._download(block.telegram_file_id, source)
            stem = f"{block.draft_id}/{block.id}"
            converted = await media.convert(block.kind, source, self.settings.media_dir, stem)
        except (MediaError, DraftError) as refusal:
            error, too_slow = str(refusal), isinstance(refusal, SlowMedia)
        except asyncio.CancelledError:
            # The bot is being stopped, and the file is not to blame.
            await self._return_attempt(block)
            raise
        except Exception:
            # Left pending, this block would be taken again and again and hold up all the others.
            logger.exception("Block %s was not converted", block.id)
            error = NOT_CONVERTED
        await self._store(block, converted, error, too_slow)
        source.unlink(missing_ok=True)
        return True

    async def _take(self) -> tuple[Block | None, bool]:
        """The next file and whether it may be tried. The attempt is saved before the work starts:
        a file that kills the process would otherwise be the first one again after every restart.
        """
        async with self.sessions() as session:
            block = await session.scalar(
                select(Block)
                .join(Draft, Draft.id == Block.draft_id)
                .where(Block.media_state == MediaState.PENDING, Draft.status != Status.DELETED)
                .order_by(Block.id)
                .limit(1)
                # The person may be replacing this file right now.
                .with_for_update(of=Block)
            )
            may_try = block is not None and block.media_attempts < MAX_ATTEMPTS
            if may_try:
                block.media_attempts += 1
                await session.commit()
        return block, may_try

    async def _return_attempt(self, block: Block) -> None:
        async with self.sessions() as session:
            await session.execute(
                update(Block)
                .where(Block.id == block.id, Block.media_attempts > 0)
                .values(media_attempts=Block.media_attempts - 1)
            )
            await session.commit()

    async def _require_space(self, block: Block) -> None:
        """Checked in the chat too, but files sent in a row are not on the disk yet at that moment."""
        async with self.sessions() as session:
            draft = await service.get(session, block.draft_id)
            await service.require_space(session, self.settings.media_dir, author=draft.author)

    def _source_of(self, block: Block) -> Path:
        if block.source_path:
            return self.settings.media_dir / block.source_path
        return self.settings.media_dir / str(block.draft_id) / f"in-{block.id}"

    async def _download(self, file_id: str, target: Path) -> None:
        target.parent.mkdir(parents=True, exist_ok=True)
        for pause in (*DOWNLOAD_PAUSES, None):
            try:
                await self.bot.download(file_id, target, timeout=DOWNLOAD_TIMEOUT)
                return
            except TelegramBadRequest as error:
                logger.warning("Telegram refused to give a file: %s", error)
                break
            except (TelegramAPIError, ClientError, TimeoutError) as error:
                # Only the type: the address of a file contains the bot token.
                logger.warning("File was not downloaded: %s", type(error).__name__)
                if pause:
                    await asyncio.sleep(max(pause, getattr(error, "retry_after", 0)))
        raise MediaError(NOT_DOWNLOADED)

    async def _store(
        self, taken: Block, converted: Converted | None, error: str | None, too_slow: bool
    ) -> None:
        """The person could remove the block, replace its file or delete the draft in the meantime."""
        async with self.sessions() as session:
            query = select(Draft).where(Draft.id == taken.draft_id).with_for_update()
            draft = await session.scalar(query)
            if draft is None or draft.status is Status.DELETED:
                media.remove_files(self.settings.media_dir, taken.draft_id)
                return
            skipped = self._skip_similar(draft, taken) if too_slow else []
            block = next((block for block in draft.blocks if block.id == taken.id), None)
            if block is None:
                if converted:
                    media.remove_file(self.settings.media_dir, converted.file, converted.poster)
            elif block.telegram_file_id == taken.telegram_file_id:
                block.source_path = None
                block.media_error = error
                block.media_state = MediaState.READY if converted else MediaState.FAILED
                if converted:
                    block.file_path, block.poster_path = converted.file, converted.poster
                    block.width, block.height = converted.width, converted.height
                service.touch(draft)
            await session.commit()
        media.remove_file(self.settings.media_dir, *skipped)

    def _skip_similar(self, draft: Draft, slow: Block) -> list[str | None]:
        """One draft must not hold up the files of everybody else for hours. Returns files to delete."""
        pending = [block for block in draft.blocks if block.media_state is MediaState.PENDING]
        waiting = [block for block in pending if block.kind is slow.kind and block.id != slow.id]
        sources = [block.source_path for block in waiting]
        for block in waiting:
            block.source_path, block.media_state, block.media_error = None, MediaState.FAILED, NOT_TRIED
        if waiting:
            service.touch(draft)
        return sources

    # Publishing

    async def publish_waiting(self) -> bool:
        async with self.sessions() as session:
            query = select(Draft.id).where(Draft.status == Status.PUBLISHING).order_by(Draft.updated_at)
            waiting = list(await session.scalars(query))
        for draft_id in waiting:
            # Marks the draft as failed by itself when something goes wrong.
            await publishing.publish_draft(self.sessions, self.publisher, self.settings, draft_id)
        return False

    # Cards

    async def draw_due_cards(self) -> bool:
        async with self.sessions() as session:
            query = select(Draft.id).where(Draft.card_due_at <= service.now()).order_by(Draft.card_due_at)
            due = list(await session.scalars(query))
        for draft_id in due:
            await self._draw(draft_id)
        return False

    async def _draw(self, draft_id: int) -> None:
        async with self.sessions() as session:
            draft = await service.get(session, draft_id)
            viewers = await self._viewers(session, draft)
            asked = await service.get(session, draft.asks_draft_id) if draft.asks_draft_id else None
        seen, resend, pause = draft.card_due_at, draft.card_resend, 0
        shown = {card.chat_id: card for card in draft.cards}
        try:
            assembled = assemble(draft, self.settings.media_dir)
            older = cards.older_of(asked, assemble(asked, self.settings.media_dir)) if asked else None
            page = Page(assembled)
            for viewer in viewers:
                card = cards.render(draft, assembled, viewer, self.settings, older)
                picture = page if cards.shows_page(draft, viewer) else None
                move = resend and viewer.id == draft.author_id
                old = shown.get(viewer.telegram_id)
                delay = await self._try_to_show(draft, card, picture, viewer.telegram_id, old, move)
                pause = max(pause, delay)
                if move and not delay:
                    resend = False
        except Exception:
            logger.exception("Cards of draft %s were not drawn", draft_id)
            pause = BROKEN_CARD_PAUSE
        retry_at = service.now() + timedelta(seconds=pause) if pause else None
        await self._settle(draft_id, seen, retry_at, resend)

    async def _viewers(self, session: AsyncSession, draft: Draft) -> list[User]:
        """The author, chats that already have a card and, during a review, every administrator."""
        chats = [card.chat_id for card in draft.cards]
        wanted = [User.telegram_id.in_(chats), User.id == draft.author_id]
        if draft.status is Status.REVIEW:
            wanted.append(User.role == Role.ADMIN)
        query = select(User).where(
            or_(*wanted), User.telegram_id.is_not(None), User.role.in_((Role.ADMIN, Role.AUTHOR))
        )
        return list(await session.scalars(query.order_by(User.id)))

    async def _try_to_show(
        self, draft: Draft, card: Card, page: Page | None, chat_id: int, old: DraftCard | None, move: bool
    ) -> int:
        """Returns after how many seconds to try again, 0 when there is no need."""
        try:
            await self._show(draft, card, page, chat_id, old, move)
        except TelegramRetryAfter as error:
            return error.retry_after
        except (TelegramNetworkError, TelegramServerError) as error:
            logger.warning("Card of draft %s did not reach chat %s: %s", draft.id, chat_id, error)
            return NETWORK_PAUSE
        except TelegramForbiddenError:
            logger.info("Chat %s blocked the bot", chat_id)
        except TelegramAPIError as error:
            logger.warning("Telegram refused the card of draft %s in chat %s: %s", draft.id, chat_id, error)
        return 0

    async def _show(
        self, draft: Draft, card: Card, page: Page | None, chat_id: int, old: DraftCard | None, move: bool
    ) -> None:
        deleted = draft.status is Status.DELETED
        sent = old is not None and old.message_id != 0
        if sent and (deleted or not move) and await self._edit(card, page, old):
            return
        if deleted:
            return
        message_id, picture = await self._send(card, page, chat_id)
        await self._remember(draft.id, chat_id, message_id, picture)
        if sent:
            await remove_card(self.bot, old)

    async def _send(self, card: Card, page: Page | None, chat_id: int) -> tuple[int, str | None]:
        """Returns the number of the new message and which picture it shows."""
        look = {"reply_markup": card.keyboard, "parse_mode": ParseMode.HTML}
        if page and (file := await page.file()):
            try:
                message = await self.bot.send_photo(chat_id, file, caption=card.caption, **look)
                return message.message_id, page.key
            except TelegramBadRequest as error:
                logger.warning("Telegram refused the picture of a page: %s", error)
        message = await self.bot.send_message(chat_id, card.text, **look)
        return message.message_id, None

    async def _edit(self, card: Card, page: Page | None, old: DraftCard) -> bool:
        """False when there is nothing to edit any more and the card must be sent again."""
        look = {"chat_id": old.chat_id, "message_id": old.message_id, "reply_markup": card.keyboard}
        try:
            if page and old.picture != page.key and (file := await page.file()):
                picture = InputMediaPhoto(media=file, caption=card.caption, parse_mode=ParseMode.HTML)
                try:
                    await self.bot.edit_message_media(picture, **look)
                    await self._remember(old.draft_id, old.chat_id, old.message_id, page.key)
                    return True
                except TelegramBadRequest as error:
                    # The words matter more: they are updated below, with the old picture or without one.
                    logger.warning("Telegram refused the picture of a page: %s", error)
            if page and old.picture and old.picture != page.key:
                return False  # the old picture shows an old title, and the caption has none
            if old.picture:
                await self.bot.edit_message_caption(caption=card.caption, parse_mode=ParseMode.HTML, **look)
            else:
                await self.bot.edit_message_text(card.text, parse_mode=ParseMode.HTML, **look)
        except TelegramBadRequest as error:
            if "message is not modified" in error.message:
                return True
            gone = ("message to edit not found", "message can't be edited")
            if not any(reason in error.message for reason in gone):
                raise
            return False
        return True

    async def _remember(self, draft_id: int, chat_id: int, message_id: int, picture: str | None) -> None:
        card = DraftCard(draft_id=draft_id, chat_id=chat_id, message_id=message_id, picture=picture)
        async with self.sessions() as session:
            await session.merge(card)
            await session.commit()

    async def _settle(self, draft_id: int, seen: datetime, retry_at: datetime | None, resend: bool) -> None:
        async with self.sessions() as session:
            await session.execute(
                update(Draft)
                # Changed in the meantime: the draft is due again, with what is new.
                .where(Draft.id == draft_id, Draft.card_due_at == seen)
                .values(card_due_at=retry_at, card_resend=resend)
            )
            await session.commit()


async def remove_card(bot: Bot, card: DraftCard) -> None:
    where = {"chat_id": card.chat_id, "message_id": card.message_id}
    try:
        await bot.delete_message(**where)
    except TelegramBadRequest:
        # Already gone, or older than 48 hours: then at least take its buttons away.
        text = "Нова картка нижче."
        try:
            if card.picture:
                await bot.edit_message_caption(caption=text, **where)
            else:
                await bot.edit_message_text(text, **where)
        except TelegramAPIError as error:
            logger.info("Old card in chat %s was not removed: %s", card.chat_id, error)
    except TelegramAPIError as error:
        logger.warning("Old card in chat %s was not removed: %s", card.chat_id, error)
