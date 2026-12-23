"""The Telegram bot: python -m app.telegram"""

import asyncio
import logging
from contextlib import suppress

from aiogram import Bot, Dispatcher
from aiogram.client.default import DefaultBotProperties
from aiogram.client.session.aiohttp import AiohttpSession
from aiogram.client.telegram import TelegramAPIServer
from aiogram.exceptions import AiogramError, TelegramNotFound, TelegramUnauthorizedError
from aiogram.types import BotCommand
from aiogram.utils.token import TokenValidationError

from app.articles.publishing import make_publisher
from app.config import Settings, get_settings
from app.db import Sessions, make_sessions
from app.telegram.handlers import create_dispatcher
from app.telegram.worker import Worker

logger = logging.getLogger(__name__)

COMMANDS = [
    BotCommand(command="help", description="Як написати статтю"),
    BotCommand(command="webhook", description="Адреса для програми (лише адміністратор)"),
    BotCommand(command="webhooks", description="Список адрес для програм (лише адміністратор)"),
]
WHERE_TOKEN = (
    "Впишіть токен від @BotFather у backend/.env, рядок TELEGRAM_BOT_TOKEN=..., "
    "і виконайте в папці backend: docker compose up -d bot"
)
REJECTED_PAUSE = 300
NETWORK_PAUSE = 10


def make_bot(settings: Settings) -> Bot | None:
    token = settings.telegram_bot_token.get_secret_value().strip()
    if not token:
        logger.error("Бот не працює: немає токена. %s", WHERE_TOKEN)
        return None
    session = AiohttpSession(api=TelegramAPIServer.from_base(settings.telegram_api_url))
    try:
        return Bot(token, session=session, default=DefaultBotProperties(link_preview_is_disabled=True))
    except TokenValidationError:
        logger.error("Бот не працює: токен має неправильний вигляд. %s", WHERE_TOKEN)
        return None


async def connect(bot: Bot) -> None:
    """Returns when Telegram has accepted the token."""
    while True:
        try:
            me = await bot.me()
            # An address set for this token earlier would block long polling.
            await bot.delete_webhook()
            await bot.set_my_commands(COMMANDS)
        except (TelegramUnauthorizedError, TelegramNotFound):
            logger.error("Бот не працює: Telegram не приймає токен. %s", WHERE_TOKEN)
            await asyncio.sleep(REJECTED_PAUSE)
        except AiogramError as error:
            logger.warning("Немає зв'язку з Telegram, пробую далі: %s", error)
            await asyncio.sleep(NETWORK_PAUSE)
        else:
            logger.info("Бот @%s працює", me.username)
            return


async def serve(
    bot: Bot, dispatcher: Dispatcher, sessions: Sessions, settings: Settings, *, handle_signals: bool = True
) -> None:
    publisher = make_publisher(settings)
    worker = asyncio.create_task(Worker(bot, sessions, settings, publisher).run())
    try:
        await dispatcher.start_polling(
            bot,
            sessions=sessions,
            settings=settings,
            publisher=publisher,
            allowed_updates=["message", "edited_message", "callback_query"],
            # One by one: photos of an album must keep their order.
            handle_as_tasks=False,
            handle_signals=handle_signals,
            close_bot_session=False,
        )
    finally:
        worker.cancel()
        with suppress(asyncio.CancelledError):
            await worker


async def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    for noisy in ("aiogram.event", "httpx"):
        logging.getLogger(noisy).setLevel(logging.WARNING)
    settings = get_settings()
    bot = make_bot(settings)
    if bot is None:
        # Not an exit: Docker would restart the container forever.
        await asyncio.Event().wait()
        return
    async with bot:
        await connect(bot)
        await serve(bot, create_dispatcher(), make_sessions(), settings)


if __name__ == "__main__":
    asyncio.run(main())
