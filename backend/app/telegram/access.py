"""Who may use the bot: the first administrator, access requests and the answer to them."""

import asyncio
import logging
from collections.abc import Awaitable, Callable, Coroutine
from html import escape
from typing import Any

from aiogram import BaseMiddleware, Bot
from aiogram.enums import ParseMode
from aiogram.exceptions import TelegramAPIError, TelegramBadRequest
from aiogram.filters.callback_data import CallbackData
from aiogram.types import CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup, Message
from aiogram.types import User as Person
from sqlalchemy import select, text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession

from app.articles.service import DraftError
from app.db import Sessions
from app.users.models import Role, User

logger = logging.getLogger(__name__)

MAX_ALERT = 200
DECISIONS = {
    Role.ADMIN: "вже адміністратор",
    Role.AUTHOR: "доступ дозволено",
    Role.BLOCKED: "у доступі відмовлено",
    Role.PENDING: "чекає на рішення",
}


class WaitForDatabase(BaseMiddleware):
    """While the database is away, a message waits here instead of being lost.

    Telegram keeps what comes meanwhile, and repeats this message too when the bot is stopped now.
    """

    PAUSE = 2

    async def __call__(
        self, handler: Callable[[Any, dict[str, Any]], Awaitable[Any]], event: Any, data: dict[str, Any]
    ) -> Any:
        waiting = False
        while True:
            try:
                async with data["sessions"]() as session:
                    await session.execute(text("select 1"))
                break
            except (SQLAlchemyError, OSError) as error:
                if not waiting:
                    logger.warning("The bot waits for the database: %.200s", error)
                waiting = True
                await asyncio.sleep(self.PAUSE)
        if waiting:
            logger.info("The database is back")
        return await handler(event, data)


class AccessButton(CallbackData, prefix="access"):
    allow: bool
    user_id: int


async def answer_press(callback: CallbackQuery, text: str | None = None, *, alert: bool = False) -> None:
    """Telegram takes an answer only for a short time, and the bot may be late after a restart.

    The press itself has worked by then, so a late answer must not turn into an error.
    """
    try:
        await callback.answer(text[:MAX_ALERT] if text else None, show_alert=alert)
    except TelegramAPIError as error:  # late, or Telegram itself is unwell or asks to slow down
        logger.info("The press of a button was not answered: %s", error)


_background: set[asyncio.Task] = set()


def later(work: Coroutine[Any, Any, None]) -> None:
    """For what may take long: the bot takes one press or message at a time."""
    task = asyncio.create_task(work)
    _background.add(task)  # or the task may be collected before it ends
    task.add_done_callback(_background.discard)


async def identify(session: AsyncSession, person: Person) -> tuple[User, bool]:
    """The user behind a Telegram account and whether this is the first contact."""
    user = await session.scalar(select(User).where(User.telegram_id == person.id))
    name = person.full_name[:200]
    if user is None:
        user = User(name=name, telegram_id=person.id, role=Role.PENDING)
        session.add(user)
        await session.flush()
        return user, True
    # A person linked to the site keeps the name from the site.
    if not user.site_author:
        user.name = name
    return user, False


async def admin_chats(session: AsyncSession) -> list[int]:
    query = select(User.telegram_id).where(User.role == Role.ADMIN, User.telegram_id.is_not(None))
    return list(await session.scalars(query.order_by(User.id)))


def _request(user: User, username: str | None) -> tuple[str, InlineKeyboardMarkup]:
    lines = ["<b>Запит на доступ</b>", escape(user.name, quote=False)]
    if username:
        lines.append(f"@{username}")
    lines.append(f"ID: <code>{user.telegram_id}</code>")
    buttons = [
        InlineKeyboardButton(text=label, callback_data=AccessButton(allow=allow, user_id=user.id).pack())
        for label, allow in (("Дозволити", True), ("Відмовити", False))
    ]
    return "\n".join(lines), InlineKeyboardMarkup(inline_keyboard=[buttons])


async def send_request(bot: Bot, chat_id: int, user: User, username: str | None = None) -> None:
    text, keyboard = _request(user, username)
    try:
        await bot.send_message(chat_id, text, parse_mode=ParseMode.HTML, reply_markup=keyboard)
    except TelegramAPIError as error:
        # One administrator who blocked the bot must not hide the request from the others.
        logger.warning("Access request was not delivered to chat %s: %s", chat_id, error)


def _become_admin(telegram_id: int) -> str:
    return (
        f"Ваш Telegram ID: <code>{telegram_id}</code>\n\n"
        "У бота ще немає адміністратора. Щоб стати ним, виконайте в папці backend:\n"
        f"<code>docker compose exec bot python -m app.cli admin {telegram_id}</code>\n\n"
        "Щоб статті були підписані учасником команди з сайту, додайте його в кінці, наприклад "
        "<code>--author nazarii</code>. Потім напишіть сюди ще раз."
    )


class Access(BaseMiddleware):
    """Lets authors and administrators through and answers everyone else."""

    def __init__(self) -> None:
        # An album is up to ten messages, but it needs one answer.
        self._answered_album: str | None = None

    async def __call__(
        self,
        handler: Callable[[Any, dict[str, Any]], Awaitable[Any]],
        event: Message | CallbackQuery,
        data: dict[str, Any],
    ) -> Any:
        sessions: Sessions = data["sessions"]
        async with sessions() as session:
            user, is_new = await identify(session, event.from_user)
            admins = await admin_chats(session) if user.role is Role.PENDING else []
            await session.commit()
        if user.role in (Role.ADMIN, Role.AUTHOR):
            return await handler(event, data | {"user": user})
        if isinstance(event, CallbackQuery):
            await answer_press(event)
        elif user.role is Role.PENDING and not event.edit_date:
            await self._answer(event, user, admins, is_new)

    async def _answer(self, message: Message, user: User, admins: list[int], is_new: bool) -> None:
        if message.media_group_id:
            if message.media_group_id == self._answered_album:
                return
            self._answered_album = message.media_group_id
        if not admins:
            await message.answer(_become_admin(user.telegram_id), parse_mode=ParseMode.HTML)
        elif is_new:
            await message.answer("Запит на доступ надіслано адміністраторам. Я напишу, коли вони вирішать.")
            for chat_id in admins:
                await send_request(message.bot, chat_id, user, message.from_user.username)
        else:
            await message.answer("Ваш запит ще чекає на рішення адміністратора.")


async def send_waiting(bot: Bot, sessions: Sessions, chat_id: int) -> None:
    """Requests made before there was any administrator reach the first one this way."""
    async with sessions() as session:
        query = select(User).where(User.role == Role.PENDING, User.telegram_id.is_not(None))
        waiting = list(await session.scalars(query.order_by(User.id)))
    for user in waiting:
        await send_request(bot, chat_id, user)


async def decide(
    callback: CallbackQuery, callback_data: AccessButton, bot: Bot, sessions: Sessions, user: User
) -> None:
    if not user.is_admin:
        raise DraftError("Це може лише адміністратор.")
    async with sessions() as session:
        person = await session.get(User, callback_data.user_id, with_for_update=True)
        if person is None:
            raise DraftError("Такої людини вже немає в списку.")
        # The second press, also by another administrator, only shows what was decided.
        decided_now = person.role is Role.PENDING
        if decided_now:
            person.role = Role.AUTHOR if callback_data.allow else Role.BLOCKED
            await session.commit()
    result = f"{person.name}: {DECISIONS[person.role]}."
    await answer_press(callback, result)
    if decided_now:
        await _tell(bot, person)
    try:
        await bot.edit_message_text(
            result, chat_id=callback.from_user.id, message_id=callback.message.message_id
        )
    except TelegramBadRequest as error:
        logger.info("Access request message was not updated: %s", error)


async def _tell(bot: Bot, person: User) -> None:
    text = "Адміністратор відмовив у доступі."
    if person.role is Role.AUTHOR:
        text = "Доступ є. Надсилайте текст, фото й відео для статті. Як це працює: /help"
    try:
        await bot.send_message(person.telegram_id, text)
    except TelegramAPIError as error:
        logger.warning("The decision was not delivered to chat %s: %s", person.telegram_id, error)
