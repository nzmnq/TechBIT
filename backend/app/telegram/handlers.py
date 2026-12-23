"""Everything a person can do in the chat with the bot."""

import asyncio
import logging
import uuid
from html import escape

from aiogram import Bot, Dispatcher, F
from aiogram.enums import ChatType, ParseMode
from aiogram.exceptions import TelegramBadRequest
from aiogram.filters import Command, CommandObject, ExceptionTypeFilter
from aiogram.filters.callback_data import CallbackData
from aiogram.types import (
    CallbackQuery,
    ErrorEvent,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    Message,
)
from sqlalchemy.ext.asyncio import AsyncSession

from app.articles import media, publishing, service
from app.articles.assemble import assemble
from app.articles.models import Draft
from app.articles.publishing import Publisher
from app.articles.service import DraftError
from app.config import Settings
from app.db import Sessions
from app.hooks import service as hooks
from app.hooks.models import Webhook
from app.hooks.service import HookError
from app.telegram import access, intake, preview
from app.telegram.access import Access, AccessButton, answer_press
from app.telegram.cards import Action, DraftButton, button, offers
from app.users.models import User

logger = logging.getLogger(__name__)

ONLY_ADMIN = "Це може лише адміністратор."
SERVICE_MESSAGES = F.pinned_message | F.message_auto_delete_timer_changed | F.chat_background_set

HELP = """Надсилайте сюди текст, фото й відео, як у звичайний чат. З них складеться стаття для сайту.

1. Перший рядок першого повідомлення стане заголовком.
2. Далі йдуть текст, фото й відео в тому порядку, в якому ви їх надсилаєте.
3. Щоб виправити текст, відредагуйте своє повідомлення в Telegram.
4. Під повідомленнями з'явиться картка: на ній видно, що вийшло, і є кнопки.

Файли .md і .txt теж підходять. Один файл може важити до 20 МБ."""

HELP_AUTHOR = "\n\nКоли стаття готова, натисніть «Надіслати на перевірку». Опублікує її адміністратор."

HELP_ADMIN = """

Стаття з'явиться на сайті, коли ви натиснете «Опублікувати».

/webhook Назва: створити адресу, через яку програма може пропонувати статті
/webhooks: показати такі адреси й відкликати зайві"""


class HookButton(CallbackData, prefix="hook"):
    webhook_id: uuid.UUID


def _starts_with_command(message: Message) -> bool:
    return any(entity.type == "bot_command" and entity.offset == 0 for entity in message.entities or [])


async def send_help(message: Message, bot: Bot, sessions: Sessions, user: User) -> None:
    await message.answer(HELP + (HELP_ADMIN if user.is_admin else HELP_AUTHOR))
    if user.is_admin:
        await access.send_waiting(bot, sessions, message.chat.id)


async def unknown_command(message: Message) -> None:
    await message.answer("Такої команди немає. Як користуватися ботом: /help")


# Content


async def take_message(
    message: Message, bot: Bot, sessions: Sessions, settings: Settings, user: User
) -> None:
    await intake.accept(message, bot, sessions, settings, user)


async def take_edit(message: Message, bot: Bot, sessions: Sessions, user: User) -> None:
    if answer := await intake.revise(message, bot, sessions, user):
        await message.reply(answer)


# Buttons under a draft

# Previews are sent in the background: uploading a video must not hold up other messages.
_previews: set[asyncio.Task] = set()


def _require_ready(draft: Draft, settings: Settings) -> None:
    """The button may be pressed on a card that is already out of date."""
    if service.media_pending(draft):
        raise DraftError("Фото чи відео ще обробляються, спробуйте за хвилину.")
    if problems := assemble(draft, settings.media_dir).article.problems:
        raise DraftError(problems[0])


async def _apply(session: AsyncSession, draft: Draft, actor: User, action: Action, settings: Settings) -> str:
    """Change the draft and return a short answer for the person."""
    match action:
        case Action.PUBLISH:
            await service.approve(session, draft, actor)
            _require_ready(draft, settings)
            return "Публікую…"
        case Action.SUBMIT:
            await service.submit(session, draft, actor)
            _require_ready(draft, settings)
            if draft.author_id != actor.id:
                return "Тепер автор не може нічого змінити. Перегляньте статтю й тоді опублікуйте."
            return "Надіслано на перевірку."
        case Action.REMOVE_LAST:
            await service.remove_last(session, draft, actor)
            return "Останню частину прибрано."
        case Action.DELETE:
            await service.delete(session, draft, actor)
            return "Чернетку видалено."
        case Action.TITLE:
            if not offers(draft, actor, Action.TITLE):
                raise DraftError("Зараз заголовок змінити не можна.")
            (await intake.state_of(session, actor)).title_draft_id = draft.id
            return ""
        case Action.KEEP_TITLE:
            state = await intake.state_of(session, actor)
            if state.title_draft_id != draft.id:
                raise DraftError("Ця кнопка вже не діє.")
            state.title_draft_id = None
            return ""
        case Action.PREVIEW:
            if not offers(draft, actor, Action.PREVIEW):
                raise DraftError("Зараз цю чернетку переглянути не можна.")
            return "Надсилаю статтю."
    raise DraftError("Ця кнопка вже не діє.")


async def _withdraw(sessions: Sessions, publisher: Publisher | None, draft_id: int, actor: User) -> str:
    # Also after a failure: part of the article may already be on the site.
    await publishing.withdraw_draft(sessions, publisher, draft_id, actor.id)
    async with sessions() as session:
        draft = await service.get(session, draft_id, lock=True)
        remark = await intake.resume(session, draft, actor)
        await session.commit()
    return "Стаття знову чернетка." + remark


async def press_draft_button(
    callback: CallbackQuery,
    callback_data: DraftButton,
    bot: Bot,
    sessions: Sessions,
    settings: Settings,
    publisher: Publisher | None,
    user: User,
) -> None:
    action, draft_id = callback_data.action, callback_data.draft_id
    if action is Action.WITHDRAW:
        await answer_press(callback, await _withdraw(sessions, publisher, draft_id, user))
        return
    async with sessions() as session:
        draft = await service.get(session, draft_id, lock=True)
        before = list(draft.blocks)
        answer = await _apply(session, draft, await session.get(User, user.id), action, settings)
        await session.commit()
    if action is Action.DELETE:
        media.remove_files(settings.media_dir, draft_id)
    elif action is Action.REMOVE_LAST:
        # Otherwise the removed files would still count towards the limit of the author.
        for block in set(before).difference(draft.blocks):
            media.remove_file(settings.media_dir, block.file_path, block.poster_path)
    await answer_press(callback, answer)
    chat_id = callback.from_user.id
    if action is Action.TITLE:
        keep = InlineKeyboardMarkup(inline_keyboard=[[button("Не змінювати", Action.KEEP_TITLE, draft_id)]])
        text = f"Надішліть новий заголовок для чернетки №{draft_id} одним повідомленням."
        await bot.send_message(chat_id, text, reply_markup=keep)
    elif action is Action.KEEP_TITLE:
        await _replace(callback, "Заголовок лишається таким, як був.")
    elif action is Action.PREVIEW:
        assembled = assemble(draft, settings.media_dir)
        task = asyncio.create_task(preview.send(bot, chat_id, assembled, service.media_pending(draft)))
        _previews.add(task)
        task.add_done_callback(_previews.discard)


async def _replace(callback: CallbackQuery, text: str, keyboard: InlineKeyboardMarkup | None = None) -> None:
    """Redraw the message under the pressed button."""
    try:
        await callback.bot.edit_message_text(
            text,
            chat_id=callback.from_user.id,
            message_id=callback.message.message_id,
            reply_markup=keyboard,
        )
    except TelegramBadRequest as error:
        logger.info("Message under a button was not updated: %s", error)


# Webhooks


async def create_webhook(message: Message, command: CommandObject, sessions: Sessions, user: User) -> None:
    if not user.is_admin:
        raise DraftError(ONLY_ADMIN)
    if not command.args:
        await message.answer("Додайте назву: /webhook Новини партнерів")
        return
    async with sessions() as session:
        webhook, url = await hooks.create_webhook(session, command.args, await session.get(User, user.id))
        await session.commit()
    await message.answer(
        f"Вебхук «{escape(webhook.name, quote=False)}» створено. Його адреса:\n"
        f"<code>{escape(url, quote=False)}</code>\n\n"
        "Збережіть її зараз: удруге показати не зможу. Нікому стороннім не передавайте: хто знає адресу, "
        "той може пропонувати статті. Відкликати її можна командою /webhooks.",
        parse_mode=ParseMode.HTML,
    )


def _webhook_list(webhooks: list[Webhook]) -> tuple[str, InlineKeyboardMarkup | None]:
    if not webhooks:
        return "Активних вебхуків немає. Створити: /webhook Назва", None
    rows = []
    for hook in webhooks:
        data = HookButton(webhook_id=hook.id).pack()
        rows.append([InlineKeyboardButton(text=f"Відкликати «{hook.name}»", callback_data=data)])
    names = "\n".join(f"• {hook.name}" for hook in webhooks)
    return f"Активні вебхуки:\n{names}"[:4000], InlineKeyboardMarkup(inline_keyboard=rows)


async def list_webhooks(message: Message, sessions: Sessions, user: User) -> None:
    if not user.is_admin:
        raise DraftError(ONLY_ADMIN)
    async with sessions() as session:
        text, keyboard = _webhook_list(await hooks.list_active(session))
    await message.answer(text, reply_markup=keyboard)


async def revoke_webhook(
    callback: CallbackQuery, callback_data: HookButton, sessions: Sessions, user: User
) -> None:
    if not user.is_admin:
        raise DraftError(ONLY_ADMIN)
    async with sessions() as session:
        webhook = await hooks.revoke(session, callback_data.webhook_id)
        await session.commit()
        text, keyboard = _webhook_list(await hooks.list_active(session))
    await answer_press(callback, f"Вебхук «{webhook.name}» більше не діє.")
    await _replace(callback, text, keyboard)


# Errors


async def refuse(event: ErrorEvent) -> None:
    """A refusal is an answer, not a failure."""
    await _answer(event, str(event.exception))


async def report(event: ErrorEvent) -> None:
    logger.error("Update %s failed", event.update.update_id, exc_info=event.exception)
    await _answer(event, "Сталася помилка. Спробуйте ще раз трохи згодом.")


async def _answer(event: ErrorEvent, text: str) -> None:
    update = event.update
    if update.callback_query:
        await answer_press(update.callback_query, text, alert=True)
    elif message := update.message or update.edited_message:
        await message.reply(text)


def create_dispatcher() -> Dispatcher:
    dispatcher = Dispatcher(disable_fsm=True)
    gate = Access()
    dispatcher.message.filter(F.chat.type == ChatType.PRIVATE)
    dispatcher.edited_message.filter(F.chat.type == ChatType.PRIVATE)
    dispatcher.callback_query.filter(F.message.chat.type == ChatType.PRIVATE)
    for observer in (dispatcher.message, dispatcher.edited_message, dispatcher.callback_query):
        observer.middleware(gate)

    dispatcher.message.register(send_help, Command("start", "help"))
    dispatcher.message.register(create_webhook, Command("webhook"))
    dispatcher.message.register(list_webhooks, Command("webhooks"))
    dispatcher.message.register(unknown_command, _starts_with_command)
    dispatcher.message.register(take_message, ~SERVICE_MESSAGES)
    dispatcher.edited_message.register(take_edit)
    dispatcher.callback_query.register(access.decide, AccessButton.filter())
    dispatcher.callback_query.register(press_draft_button, DraftButton.filter())
    dispatcher.callback_query.register(revoke_webhook, HookButton.filter())
    dispatcher.error.register(refuse, ExceptionTypeFilter(DraftError, HookError))
    dispatcher.error.register(report)
    return dispatcher
