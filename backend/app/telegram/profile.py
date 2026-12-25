"""What people see of the bot before they write to it: its name, descriptions, picture and commands."""

import logging
from pathlib import Path

from aiogram import Bot
from aiogram.exceptions import AiogramError
from aiogram.types import BotCommand, BotCommandScopeChat, FSInputFile, InputProfilePhotoStatic

from app.db import Sessions
from app.telegram.access import admin_chats

logger = logging.getLogger(__name__)

NAME = "WheelGuard: статті"
SHORT = "Статті для сайту WheelGuard. Надсилайте текст, фото й відео, як у звичайний чат."
DESCRIPTION = (
    "Тут складають статті для сайту WheelGuard.\n\n"
    "Надсилайте текст, фото й відео звичайними повідомленнями. "
    "Бот збере з них статтю, а опублікує її адміністратор."
)
AVATAR = Path(__file__).parent / "avatar.jpg"

DRAFTS = BotCommand(command="drafts", description="Незавершені чернетки")
PUBLISHED = BotCommand(command="published", description="Статті на сайті: зняти або видалити")
WEBHOOKS = BotCommand(command="webhooks", description="Адреси для програм")
HELP = BotCommand(command="help", description="Як написати статтю")
COMMANDS = [DRAFTS, HELP]
ADMIN_COMMANDS = [DRAFTS, PUBLISHED, WEBHOOKS, HELP]


async def show_admin_commands(bot: Bot, chat_id: int) -> None:
    try:
        await bot.set_my_commands(ADMIN_COMMANDS, scope=BotCommandScopeChat(chat_id=chat_id))
    except AiogramError as error:
        logger.info("Commands were not set in chat %s: %s", chat_id, error)


async def set_up(bot: Bot, sessions: Sessions) -> None:
    """Changes only what differs: Telegram allows few such changes a day."""
    async with sessions() as session:
        chats = await admin_chats(session)
    for chat_id in chats:
        await show_admin_commands(bot, chat_id)
    for change in (_name, _short, _description, _avatar):
        try:
            await change(bot)
        except AiogramError as error:
            logger.warning("The profile of the bot was not updated: %s", error)


async def _name(bot: Bot) -> None:
    if (await bot.get_my_name()).name != NAME:
        await bot.set_my_name(NAME)


async def _short(bot: Bot) -> None:
    if (await bot.get_my_short_description()).short_description != SHORT:
        await bot.set_my_short_description(SHORT)


async def _description(bot: Bot) -> None:
    if (await bot.get_my_description()).description != DESCRIPTION:
        await bot.set_my_description(DESCRIPTION)


async def _avatar(bot: Bot) -> None:
    """A picture chosen in @BotFather stays."""
    if (await bot.get_user_profile_photos(bot.id, limit=1)).total_count == 0:
        await bot.set_my_profile_photo(InputProfilePhotoStatic(photo=FSInputFile(AVATAR)))
