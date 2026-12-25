"""Alarms of trucks in the Telegram group, where a mechanic answers with a button what was wrong."""

import asyncio
import logging
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime, timedelta
from typing import Any

from aiogram import BaseMiddleware, Bot
from aiogram.exceptions import (
    AiogramError,
    TelegramBadRequest,
    TelegramForbiddenError,
    TelegramMigrateToChat,
    TelegramNetworkError,
    TelegramRetryAfter,
    TelegramServerError,
)
from aiogram.filters.callback_data import CallbackData
from aiogram.types import CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup, Message
from pydantic import Field
from sqlalchemy import func, select, update
from sqlalchemy.orm import joinedload

from app.config import Settings
from app.db import Sessions
from app.fleet import events, service
from app.fleet.messages import text_of
from app.fleet.models import CabAlert, CabRecord
from app.fleet.service import FleetError
from app.telegram.access import answer_press, later

logger = logging.getLogger(__name__)

# Between attempts when the reason is not the alarm itself: no network or an error inside Telegram.
PAUSE = 10
# A group gets about 20 messages a minute. After a long outage the old alarms would hold up the new ones,
# so those that Telegram did not take for so long stay only in the panel.
MAX_WAIT = timedelta(days=1)

BUTTONS = (
    (("Гальмо", "brake_caliper"), ("Підшипник", "bearing")),
    (("Датчик або кабель", "sensor_cable"), ("Хибна тривога", "false_alarm")),
)
ANSWERS = {label: text for row in BUTTONS for text, label in row}
ANSWER_LINE = "\nВідповідь: "

# Groups that became supergroups, with their new ids. After a restart the next alarm finds this out again.
_moved: dict[int, int] = {}
# Sent, but the database refused to note it: without this the group would get the alarm every second.
_unsaved: dict[int, str] = {}


class AlarmButton(CallbackData, prefix="lbl"):
    alert_id: int = Field(gt=0, lt=2**63)
    label: str


def _keyboard(item: CabAlert) -> InlineKeyboardMarkup | None:
    if item.severity < 2:
        return None
    # Of a silent module nobody can say anything about the brake.
    buttons = BUTTONS[1:] if item.record.type == "module_lost" else BUTTONS
    rows = [
        [
            InlineKeyboardButton(text=text, callback_data=AlarmButton(alert_id=item.id, label=label).pack())
            for text, label in row
        ]
        for row in buttons
    ]
    return InlineKeyboardMarkup(inline_keyboard=rows)


async def send_next(bot: Bot, sessions: Sessions, settings: Settings) -> bool:
    """Sends one alarm that waits, red ones first. Returns True when there may be more.

    No row is locked meanwhile, because Telegram can take a minute to answer. The result is saved after
    the message: a crash in between sends the alarm twice, the other order could lose it.
    """
    if not settings.alarm_chat_id:
        return False
    if _unsaved:
        return await _save(sessions)
    known = joinedload(CabAlert.record), joinedload(CabAlert.cab)
    query = select(CabAlert).options(*known).where(CabAlert.message == "queued")
    async with sessions() as session:
        # A cab that sends alarms by the hundred must not hold up the first alarm of another truck.
        waiting = func.count().over(partition_by=CabAlert.dev_id)
        item = await session.scalar(query.order_by(CabAlert.severity < 3, waiting, CabAlert.id).limit(1))
    if item is None:
        return False
    if item.record.received_at < datetime.now(UTC) - MAX_WAIT:
        await _give_up_old(sessions)
        return True
    chat_id = _moved.get(settings.alarm_chat_id, settings.alarm_chat_id)
    result = "sent"
    try:
        await bot.send_message(chat_id, text_of(item, settings), reply_markup=_keyboard(item))
    except TelegramMigrateToChat as error:
        new_id = _moved[settings.alarm_chat_id] = error.migrate_to_chat_id
        logger.error("The alarm group became a supergroup. Set ALARM_CHAT_ID=%s in backend/.env", new_id)
        return True
    except (TelegramBadRequest, TelegramForbiddenError) as error:
        logger.error(
            "Alarm %s was not sent. Check ALARM_CHAT_ID in backend/.env and that the bot is in this group "
            "and may write there: %s",
            item.id,
            error,
        )
        result = "failed"
    except AiogramError as error:
        # Only alarms wait here: every step of the worker is a task of its own.
        pause = getattr(error, "retry_after", PAUSE)
        logger.warning("Alarm %s waits, next attempt in %s s: %s", item.id, pause, error)
        await asyncio.sleep(pause)
        return True
    _unsaved[item.id] = result
    return await _save(sessions)


async def _save(sessions: Sessions) -> bool:
    for alert_id, result in list(_unsaved.items()):
        async with sessions() as session:
            await session.execute(update(CabAlert).where(CabAlert.id == alert_id).values(message=result))
            await events.announce(session, events.FLEET)
            await session.commit()
        del _unsaved[alert_id]
    return True


async def _give_up_old(sessions: Sessions) -> None:
    """Counts from the moment the server got the alarm: a late one from the queue of a cab is still news."""
    old = select(CabRecord.id).where(CabRecord.received_at < datetime.now(UTC) - MAX_WAIT)
    query = update(CabAlert).where(CabAlert.message == "queued", CabAlert.record_id.in_(old))
    async with sessions() as session:
        given_up = await session.execute(query.values(message="failed"))
        await session.commit()
    logger.error("Alarms not sent, because they waited for Telegram too long: %s", given_up.rowcount)


class Answers(BaseMiddleware):
    """Takes the buttons under alarms before the rest of the bot, which only talks to known people in private.

    Anybody in the group may answer: the group itself decides who is in it.
    """

    async def __call__(
        self,
        handler: Callable[[CallbackQuery, dict[str, Any]], Awaitable[Any]],
        event: CallbackQuery,
        data: dict[str, Any],
    ) -> Any:
        if not (event.data or "").startswith("lbl:"):
            return await handler(event, data)
        expected = data["settings"].alarm_chat_id
        chat_id = event.message.chat.id if event.message else None
        if not expected or chat_id not in (expected, _moved.get(expected)):
            logger.warning("An alarm was answered in chat %s, but ALARM_CHAT_ID is %s", chat_id, expected)
            await answer_press(
                event, "Відповідати можна лише в групі, куди бот надсилає тривоги.", alert=True
            )
            return
        await _take_answer(event, data["sessions"])


async def _take_answer(callback: CallbackQuery, sessions: Sessions) -> None:
    try:
        button = AlarmButton.unpack(callback.data)
        answer = ANSWERS[button.label]
    except (LookupError, TypeError, ValueError):
        # A changed client can send anything instead of what is on the button.
        await answer_press(callback, "Такої відповіді немає.", alert=True)
        return
    person = callback.from_user
    actor = f"tg:{person.username or person.full_name}"
    async with sessions() as session:
        try:
            await service.label_alert(session, button.alert_id, button.label, actor=actor)
        except FleetError:
            await answer_press(callback, "Цієї тривоги вже немає.", alert=True)
            return
        await session.commit()
    who = f"@{person.username}" if person.username else person.full_name
    message = callback.message
    try:
        await answer_press(callback, f"Записано: {answer}")
    except AiogramError as error:
        logger.info("The press under alarm %s was not answered: %s", button.alert_id, error)
    if isinstance(message, Message) and message.text:  # of a very old message Telegram gives only the id
        text = message.text.partition(ANSWER_LINE)[0] + f"{ANSWER_LINE}{answer} ({who})"
        _newest[message.chat.id, message.message_id] = text
        if not await _show_answer(message, text):
            later(_show_answer_later(message, text))


# What the messages should say while Telegram does not take the change:
# an old answer must not replace a new one.
_newest: dict[tuple[int, int], str] = {}
RETRIES = (2, 10, 30, 60)


async def _show_answer(message: Message, text: str) -> bool:
    """The answer is already saved. False: the chat does not show it yet, and one more attempt makes sense."""
    try:
        # The buttons stay: the next mechanic may know better.
        await message.edit_text(text, reply_markup=message.reply_markup)
    except (TelegramRetryAfter, TelegramNetworkError, TelegramServerError):
        return False
    except AiogramError as error:
        logger.info("An answer is not shown in the chat: %s", error)
    _newest.pop((message.chat.id, message.message_id), None)
    return True


async def _show_answer_later(message: Message, text: str) -> None:
    key = message.chat.id, message.message_id
    for pause in RETRIES:
        await asyncio.sleep(pause)
        if _newest.get(key) != text or await _show_answer(message, text):
            return
    _newest.pop(key, None)
    logger.warning("Telegram did not take the change of message %s, the answer is saved", message.message_id)
