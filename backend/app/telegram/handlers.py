"""Everything a person can do in the chat with the bot."""

import asyncio
import logging
import uuid
from enum import StrEnum
from html import escape

from aiogram import Bot, Dispatcher, F
from aiogram.enums import ButtonStyle, ChatType, ParseMode
from aiogram.exceptions import TelegramAPIError, TelegramBadRequest, TelegramForbiddenError
from aiogram.filters import Command, CommandObject, ExceptionTypeFilter
from aiogram.filters.callback_data import CallbackData
from aiogram.types import (
    BufferedInputFile,
    CallbackQuery,
    CopyTextButton,
    ErrorEvent,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    InputMediaPhoto,
    Message,
)
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.articles import media, publishing, service
from app.articles.assemble import Assembled, assemble
from app.articles.models import BlockKind, Draft, DraftCard, DraftEvent, Status
from app.articles.publishing import Publisher
from app.articles.service import DraftError
from app.config import Settings
from app.db import Sessions
from app.hooks import service as hooks
from app.hooks.models import Webhook
from app.hooks.service import HookError
from app.telegram import access, alarms, intake, picture, preview, profile
from app.telegram.access import Access, AccessButton, answer_press, later
from app.telegram.cards import (
    CONFIRMATIONS,
    MEDIA_NAMES,
    VERSIONED,
    Action,
    DraftButton,
    SendButton,
    SwapButton,
    bold,
    button,
    counted,
    cut,
    fit,
    menu,
    moment,
    moved_to,
    name_of,
    offers,
    plural,
    question,
    render,
    swap_view,
    title_of,
    version_of,
    version_of_media,
)
from app.telegram.worker import remove_card
from app.users.models import User

logger = logging.getLogger(__name__)

ONLY_ADMIN = "Це може лише адміністратор."
REMOVED_ALREADY = "Чернетка вже змінилася, тому більше нічого не прибрано. Перегляньте оновлену картку."
CHANGED = "Чернетка змінилася. Перегляньте оновлену картку й натисніть кнопку ще раз."
NUMBERS_CHANGED = "Чернетка змінилася. Перегляньте оновлену картинку й виберіть ще раз."
SERVICE_MESSAGES = F.pinned_message | F.message_auto_delete_timer_changed | F.chat_background_set

START = """Надішліть статтю звичайними повідомленнями.

Перший рядок стане заголовком. Фото й відео стоятимуть там, де ви їх надіслали. \
Під вашими повідомленнями з'явиться картка з кнопками.

"""
START_AUTHOR = (
    "Коли закінчите, натисніть «Надіслати на перевірку» під карткою. Опублікує статтю адміністратор."
)
START_ADMIN = """Коли закінчите, натисніть «Опублікувати» під карткою.

Чернетки: /drafts
Опубліковані статті: /published
Адреси для програм: /webhooks"""

HELP = """

Щоб виправити текст, відредагуйте своє повідомлення в Telegram. Окремий жирний рядок стане підзаголовком, \
а фото, надіслані разом, стануть сіткою. Якщо видалити повідомлення в чаті, у статті воно лишиться: \
зайве прибирає «Ще», «Прибрати останнє».

Файли .md і .txt теж підходять. Якщо в .md є фото, як-от ![Підпис](foto/kolo.jpg), надішліть їх сюди ж \
файлами: бот упізнає їх за назвою й поставить на місця. Один файл може важити до 20 МБ."""


class HookAction(StrEnum):
    LIST = "list"
    SHOW = "show"
    NAME = "name"
    KEEP = "keep"
    REVOKE = "revoke"


class HookButton(CallbackData, prefix="hook"):
    action: HookAction
    webhook_id: uuid.UUID | None = None


def _starts_with_command(message: Message) -> bool:
    return any(entity.type == "bot_command" and entity.offset == 0 for entity in message.entities or [])


async def greet(
    message: Message, command: CommandObject, bot: Bot, sessions: Sessions, settings: Settings, user: User
) -> None:
    text = START + (START_ADMIN if user.is_admin else START_AUTHOR)
    await message.answer(text + HELP if command.command == "help" else text)
    if user.is_admin:
        await profile.show_admin_commands(bot, message.chat.id)
        await access.send_waiting(bot, sessions, message.chat.id)
    if command.command == "start":
        await _remind(message, sessions, settings, user)


async def _remind(message: Message, sessions: Sessions, settings: Settings, user: User) -> None:
    """In a cleared chat nothing else shows that a draft is still open."""
    async with sessions() as session:
        draft = await intake.started(session, user)
        if draft is None:
            return
        intake.write_into(await intake.state_of(session, user), draft.id)
        await session.commit()
    name = name_of(draft, assemble(draft, settings.media_dir))
    since = moment(draft.created_at, settings)
    rows = [
        [button("Продовжити", Action.OPEN, draft.id)],
        [button("Нова стаття", Action.NEW, draft.id)],
    ]
    await message.answer(
        f"Відкрита чернетка {name}, почата {since}. Нові повідомлення йдуть у неї.",
        reply_markup=InlineKeyboardMarkup(inline_keyboard=rows),
    )


async def unknown_command(message: Message) -> None:
    await message.answer("Такої команди немає. Як користуватися ботом: /help")


# Content


async def take_message(
    message: Message, bot: Bot, sessions: Sessions, settings: Settings, user: User
) -> None:
    if message.text and await _take_webhook_name(message, sessions, user):
        return
    await intake.accept(message, bot, sessions, settings, user)


async def take_edit(message: Message, bot: Bot, sessions: Sessions, user: User) -> None:
    if answer := await intake.revise(message, bot, sessions, user):
        await message.reply(answer)


# Drafts

STATUSES = {
    Status.COLLECTING: "пишеться",
    Status.REVIEW: "на перевірці",
    Status.FAILED: "не вдалося опублікувати",
}


async def list_drafts(message: Message, sessions: Sessions, settings: Settings, user: User) -> None:
    async with sessions() as session:
        drafts = await service.unfinished(session, user)
    if not drafts:
        await message.answer("Незавершених чернеток немає. Надішліть текст, і я почну нову.")
        return
    await _send_list(message, "Незавершені чернетки", drafts, settings)


async def list_published(message: Message, sessions: Sessions, settings: Settings, user: User) -> None:
    """The way to an article on the site when its card is lost in the chat."""
    if not user.is_admin:
        raise DraftError(ONLY_ADMIN)
    async with sessions() as session:
        drafts = await service.published(session)
    if not drafts:
        await message.answer("Бот ще нічого не опублікував.")
        return
    await _send_list(message, "Опубліковані статті", drafts, settings)


async def _send_list(message: Message, heading: str, drafts: list[Draft], settings: Settings) -> None:
    lines, rows = [f"<b>{heading}</b>"], []
    for draft in drafts:
        title = title_of(assemble(draft, settings.media_dir), 100)
        status = f", {STATUSES[draft.status]}" if draft.status in STATUSES else ""
        lines.append(f"№{draft.id}{status}: {escape(title, quote=False)}")
        rows.append([button(cut(f"№{draft.id} {title}", 40), Action.OPEN, draft.id)])
    keyboard = InlineKeyboardMarkup(inline_keyboard=rows)
    await message.answer(fit(lines), reply_markup=keyboard, parse_mode=ParseMode.HTML)


async def _open(
    session: AsyncSession, draft: Draft, user: User, chat_id: int
) -> tuple[str, DraftCard | None]:
    """Asks for a new card at the end of the chat. Returns an answer and the card to take away."""
    if not user.is_admin and draft.author_id != user.id:
        raise DraftError("Це чернетка іншої людини.")
    if draft.status is Status.DELETED:
        raise DraftError(moved_to(draft) if draft.asks_draft_id else "Цю чернетку видалено.")
    answer = ""
    if draft.status is Status.COLLECTING and draft.author_id == user.id:
        (await intake.state_of(session, user)).open_draft_id = draft.id
        answer = "Нові повідомлення тепер ідуть у цю чернетку."
    return answer, _move_card(draft, chat_id)


def _move_card(draft: Draft, chat_id: int) -> DraftCard | None:
    """The worker sends a new card to the end of the chat. Returns the old one, to be taken away."""
    old = None
    card = next((card for card in draft.cards if card.chat_id == chat_id), None)
    if card is None:
        draft.cards.append(DraftCard(chat_id=chat_id, message_id=0))
    else:
        if card.message_id:
            old = DraftCard(chat_id=chat_id, message_id=card.message_id, picture=card.picture)
        card.message_id, card.picture = 0, None
    service.touch(draft)
    return old


# Buttons under a draft


def _require_author(draft: Draft, actor: User) -> None:
    if draft.author_id != actor.id:
        raise DraftError("Це не ваша чернетка.")


async def _apply(session: AsyncSession, draft: Draft, actor: User, action: Action) -> str:
    """Change the draft and return a short answer for the person."""
    match action:
        case Action.TITLE:
            if not offers(draft, actor, Action.TITLE):
                raise DraftError("Зараз заголовок змінити не можна.")
            state = await intake.state_of(session, actor)
            state.title_draft_id, state.naming_webhook = draft.id, False
            service.touch(draft)  # the menu under the card closes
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
            return "Показую статтю тут, у чаті."
        case Action.NEW | Action.APART | Action.JOIN:
            return await _sort_out(session, draft, actor, action)
    raise DraftError("Ця кнопка вже не діє.")


def _answered(draft: Draft) -> str:
    """What to say when the author has already chosen: a double tap is not a mistake."""
    if draft.asks_draft_id and draft.status is Status.DELETED:
        return f"Ви вже відповіли: усе додано до чернетки №{draft.asks_draft_id}."
    if not draft.asks_draft_id and draft.status is Status.COLLECTING:
        return f"Ви вже відповіли: це окрема чернетка №{draft.id}."
    return ""


async def _sort_out(session: AsyncSession, draft: Draft, actor: User, action: Action) -> str:
    """What belongs to which article. Every answer also says where the next messages go."""
    _require_author(draft, actor)
    state = await intake.state_of(session, actor)
    if action is Action.NEW:
        current = await intake.started(session, actor)
        if current and current.id != draft.id:
            raise DraftError(
                f"Ця кнопка вже не діє: зараз відкрита чернетка №{current.id}. Надішліть /start ще раз."
            )
        intake.write_into(state, None)
        return "Наступне повідомлення почне нову статтю."
    if answer := _answered(draft):
        return answer
    if action is Action.APART:
        await service.keep_apart(session, draft, actor)
        intake.write_into(state, draft.id)
        return f"Гаразд, це окрема чернетка №{draft.id}. Нові повідомлення йдуть у неї."
    older = draft.asks_draft_id
    await service.join(session, draft, actor)
    intake.write_into(state, older)
    return f"Додано до чернетки №{older}. Нові повідомлення йдуть у неї."


async def _take_along(
    callback: CallbackQuery, pressed: SendButton, sessions: Sessions, settings: Settings, user: User
) -> None:
    """An article of its own, together with the photos that came right before the file."""
    files, older = [], None
    async with sessions() as session:
        draft = await service.get(session, pressed.draft_id, lock=True)
        actor = await session.get(User, user.id)
        _require_author(draft, actor)
        answer = _answered(draft)
        if not answer:
            service.require_open(draft, actor)
            older = await service.get(session, draft.asks_draft_id, lock=True)
            loose = service.loose_media(older)
            if pressed.seen != version_of_media(loose):
                service.touch(draft)
                await session.commit()
                raise DraftError(CHANGED)
            files = await service.take_along(session, draft, older, actor)
            intake.write_into(await intake.state_of(session, actor), draft.id)
            await session.commit()
            answer = f"Гаразд, {counted(loose)} тепер у чернетці №{draft.id}. "
            answer += "Нові повідомлення йдуть у неї."
    media.remove_file(settings.media_dir, *files)
    if older and older.status is Status.DELETED:
        media.remove_files(settings.media_dir, older.id)
    await answer_press(callback, answer)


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
    if action in VERSIONED:
        # The card is from the time when its buttons did not say what it shows.
        unknown = SendButton(action=action, draft_id=draft_id, seen="", event=0)
        await press_send_button(callback, unknown, sessions, settings, user)
        return
    if action is Action.WITHDRAW:
        await answer_press(callback, await _withdraw(sessions, publisher, draft_id, user))
        return
    if action is Action.SWAP:
        await _show_numbered(callback, draft_id, sessions, settings, user)
        return
    if action is Action.DONE:
        await answer_press(callback)
        await _put_away(callback)
        return
    chat_id, old_card = callback.from_user.id, None
    async with sessions() as session:
        draft = await service.get(session, draft_id, lock=True)
        actor = await session.get(User, user.id)
        if action is Action.OPEN:
            answer, old_card = await _open(session, draft, actor, chat_id)
        else:
            answer = await _apply(session, draft, actor, action)
        await session.commit()
    await answer_press(callback, answer)
    if old_card:
        await remove_card(bot, old_card)
    if action is Action.TITLE:
        keep = InlineKeyboardMarkup(inline_keyboard=[[button("Не змінювати", Action.KEEP_TITLE, draft_id)]])
        text = f"Надішліть новий заголовок для чернетки №{draft_id} одним повідомленням."
        await bot.send_message(chat_id, text, reply_markup=keep)
    elif action is Action.KEEP_TITLE:
        await _replace(callback, "Заголовок лишається таким, як був.")
    elif action is Action.PREVIEW:
        assembled = assemble(draft, settings.media_dir)
        # Uploading a video must not hold up other messages.
        later(_show_all(bot, sessions, chat_id, draft_id, assembled, service.media_pending(draft)))
    elif action is Action.NEW:
        if draft.status is Status.COLLECTING and (draft.blocks or draft.title):
            name = name_of(draft, assemble(draft, settings.media_dir))
            answer += f" Чернетка {escape(name, quote=False)} лишилася в /drafts."
        await _replace(callback, answer)
    elif action is Action.JOIN and draft.status is Status.DELETED:
        media.remove_files(settings.media_dir, draft_id)


async def _show_all(
    bot: Bot, sessions: Sessions, chat_id: int, draft_id: int, assembled: Assembled, pending: bool
) -> None:
    await preview.send(bot, chat_id, assembled, pending)
    # The buttons are now far above a long article.
    async with sessions() as session:
        draft = await service.get(session, draft_id, lock=True)
        if draft.status is Status.DELETED:
            return
        old = _move_card(draft, chat_id)
        await session.commit()
    if old:
        await remove_card(bot, old)


async def _remove(
    callback: CallbackQuery, pressed: SendButton, sessions: Sessions, settings: Settings, user: User
) -> None:
    """The last part, or the ordinary photos for which files with names have left no place."""
    async with sessions() as session:
        draft = await service.get(session, pressed.draft_id, lock=True)
        if pressed.seen != version_of(draft):  # the second tap of a double one must not remove one more part
            service.touch(draft)
            await session.commit()
            raise DraftError(REMOVED_ALREADY)
        actor = await session.get(User, user.id)
        if pressed.action is Action.REMOVE_NAMELESS:
            spare = assemble(draft, settings.media_dir).spare
            blocks = [block for block in draft.blocks if block.id in spare]
            await service.remove(session, draft, actor, blocks)
            what = f"{counted(blocks)} без {'назви' if len(blocks) == 1 else 'назв'}"
        else:
            last = await service.remove_last(session, draft, actor)
            blocks = [last]
            what = f"текст «{cut(last.text, 60)}»" if last.kind is BlockKind.TEXT else MEDIA_NAMES[last.kind]
        await session.commit()
    # Otherwise the removed files would still count towards the limit of the author.
    for block in blocks:
        media.remove_file(settings.media_dir, block.file_path, block.poster_path)
    await answer_press(callback, f"Прибрано {what}.")


async def _turn(
    callback: CallbackQuery, pressed: SendButton, sessions: Sessions, settings: Settings, user: User
) -> None:
    """Only the buttons change. The next change of the draft brings the first ones back by itself."""
    async with sessions() as session:
        draft = await service.get(session, pressed.draft_id, lock=True)
        assembled = assemble(draft, settings.media_dir)
        keyboard = menu(draft, user, assembled)
        if pressed.action is Action.BACK:
            keyboard = render(draft, assembled, user, settings).keyboard
        elif keyboard is None:
            raise DraftError("Ця кнопка вже не діє.")
        if pressed.seen != version_of(draft):
            service.touch(draft)
            await session.commit()
            raise DraftError(CHANGED)
    await answer_press(callback)
    await _change_buttons(callback, keyboard)


async def _change_buttons(callback: CallbackQuery, keyboard: InlineKeyboardMarkup | None) -> None:
    try:
        await callback.bot.edit_message_reply_markup(
            chat_id=callback.from_user.id, message_id=callback.message.message_id, reply_markup=keyboard
        )
    except TelegramBadRequest as error:
        logger.info("Buttons were not changed: %s", error)


async def _replace(callback: CallbackQuery, text: str, keyboard: InlineKeyboardMarkup | None = None) -> None:
    """Redraw the message under the pressed button."""
    try:
        await callback.bot.edit_message_text(
            text,
            chat_id=callback.from_user.id,
            message_id=callback.message.message_id,
            reply_markup=keyboard,
            parse_mode=ParseMode.HTML,
        )
    except TelegramBadRequest as error:
        logger.info("Message under a button was not updated: %s", error)


# Photos that change places


def _require_photos(draft: Draft, actor: User, settings: Settings) -> Assembled:
    service.require_open(draft, actor)
    assembled = assemble(draft, settings.media_dir)
    if len(assembled.movable) < 2:
        raise DraftError("Зараз тут немає двох фото, які можна поміняти місцями.")
    return assembled


async def _numbered(assembled: Assembled) -> BufferedInputFile:
    photos = [photo.source for photo in assembled.movable]
    return BufferedInputFile(await asyncio.to_thread(picture.draw_numbered, photos), "photos.jpg")


async def _show_numbered(
    callback: CallbackQuery, draft_id: int, sessions: Sessions, settings: Settings, user: User
) -> None:
    async with sessions() as session:
        draft = await service.get(session, draft_id, lock=True)
        assembled = _require_photos(draft, user, settings)
        service.touch(draft)  # the menu under the card closes
        await session.commit()
    await answer_press(callback)
    text, keyboard = swap_view(draft, assembled)
    photos = await _numbered(assembled)
    await callback.bot.send_photo(callback.from_user.id, photos, caption=text, reply_markup=keyboard)


async def press_swap_button(
    callback: CallbackQuery, callback_data: SwapButton, sessions: Sessions, settings: Settings, user: User
) -> None:
    """The first number is only marked, the second one changes the article."""
    first, second, refusal = callback_data.first, callback_data.second, None
    async with sessions() as session:
        draft = await service.get(session, callback_data.draft_id, lock=True)
        assembled = _require_photos(draft, user, settings)
        if callback_data.seen != version_of(draft):
            refusal = NUMBERS_CHANGED
            text, keyboard = swap_view(draft, assembled)
        elif second:
            ids = [photo.block_id for photo in assembled.movable]
            lower, upper = sorted((ids.index(first) + 1, ids.index(second) + 1))
            await service.swap_photos(session, draft, user, first, second)
            await session.commit()
            assembled = assemble(draft, settings.media_dir)
            remark = f"Фото {lower} і {upper} поміняно місцями."
            text, keyboard = swap_view(draft, assembled, remark=remark)
        else:
            text, keyboard = swap_view(draft, assembled, first)
    await answer_press(callback, refusal, alert=refusal is not None)
    look = {
        "chat_id": callback.from_user.id,
        "message_id": callback.message.message_id,
        "reply_markup": keyboard,
    }
    try:
        if refusal or second:
            photos = InputMediaPhoto(media=await _numbered(assembled), caption=text)
            await callback.bot.edit_message_media(photos, **look)
        else:
            await callback.bot.edit_message_caption(caption=text, **look)
    except TelegramBadRequest as error:
        logger.info("Numbered photos were not updated: %s", error)


async def _put_away(callback: CallbackQuery) -> None:
    try:
        await callback.bot.delete_message(callback.from_user.id, callback.message.message_id)
    except TelegramBadRequest:  # older than 48 hours
        await _change_buttons(callback, None)


# Steps that cannot be taken back: the first press asks, the second one does it


def _require_ready(draft: Draft, settings: Settings) -> None:
    """The button may be pressed on a card that is already out of date."""
    if service.media_pending(draft):
        raise DraftError("Фото чи відео ще обробляються, спробуйте за хвилину.")
    if problems := assemble(draft, settings.media_dir).article.problems:
        raise DraftError(problems[0])


async def _send(
    session: AsyncSession, draft: Draft, actor: User, action: Action, outdated: bool, settings: Settings
) -> str:
    """To an administrator, to the site or away. Returns a short answer for the person."""
    draft_id = draft.id
    match action:
        case Action.CONFIRM_PUBLISH:
            await service.approve(session, draft, actor)
            answer = "Публікую…"
        case Action.CONFIRM_SUBMIT:
            await service.submit(session, draft, actor)
            answer = "Надіслано на перевірку."
            if draft.author_id != actor.id:
                answer = "Тепер автор не може нічого змінити. Перегляньте статтю й тоді опублікуйте."
        case Action.CONFIRM_DELETE:
            rejected = draft.status is Status.REVIEW
            await service.delete(session, draft, actor)
            answer = "Чернетку відхилено." if rejected else "Чернетку видалено."
            if not rejected and (await intake.state_of(session, actor)).open_draft_id == draft_id:
                answer += " Наступне повідомлення почне нову."
        case _:
            raise DraftError("Ця кнопка вже не діє.")
    if outdated:
        await session.rollback()
        service.touch(await service.get(session, draft_id, lock=True))
        await session.commit()
        raise DraftError(CHANGED)
    if action is not Action.CONFIRM_DELETE:
        _require_ready(draft, settings)
    return answer


def _consequence(draft: Draft, actor: User, action: Action) -> str:
    if action is Action.DELETE:
        told = "Автор отримає повідомлення. " if draft.author and draft.author_id != actor.id else ""
        return f"Ще нічого не видалено. Після «Так, …» текст і файли зникнуть назавжди. {told}"
    if action is Action.PUBLISH:
        return "Це ще не публікація. Після «Так, …» статтю побачать усі відвідувачі сайту."
    if draft.author_id != actor.id:
        return "Ще нічого не надіслано. Після «Так, …» автор не зможе змінити статтю, поки вона на перевірці."
    return (
        "Ще нічого не надіслано. Після «Так, …» статтю отримає адміністратор. "
        "Поки вона на перевірці, змінити її не можна."
    )


async def _ask(
    callback: CallbackQuery, pressed: SendButton, sessions: Sessions, settings: Settings, user: User
) -> None:
    action, draft_id = pressed.action, pressed.draft_id
    async with sessions() as session:
        draft = await service.get(session, draft_id, lock=True)
        actor = await session.get(User, user.id)
        last = await session.scalar(select(func.max(DraftEvent.id)).where(DraftEvent.draft_id == draft_id))
        keyboard, text = question(draft, action, last or 0), _consequence(draft, actor, action)
        outdated = pressed.seen != version_of(draft)
        # A rehearsal, so that both presses pass the same checks. It is never committed.
        await _send(session, draft, actor, CONFIRMATIONS[action][1], outdated, settings)
    await answer_press(callback, text)
    await _change_buttons(callback, keyboard)


async def _confirm(
    callback: CallbackQuery, pressed: SendButton, sessions: Sessions, settings: Settings, user: User
) -> None:
    done, author = False, None
    async with sessions() as session:
        draft = await service.get(session, pressed.draft_id, lock=True)
        title = title_of(assemble(draft, settings.media_dir), 100)
        actor = await session.get(User, user.id)
        query = select(DraftEvent).where(DraftEvent.draft_id == draft.id, DraftEvent.id > pressed.event)
        since = list(await session.scalars(query))
        own = {event.action for event in since if event.user_id == actor.id}
        if own & {"approved", "submitted", "deleted"}:
            answer = "Ви це вже підтвердили."  # a double tap is not a mistake
        else:
            outdated = bool(since) or pressed.seen != version_of(draft)
            answer = await _send(session, draft, actor, pressed.action, outdated, settings)
            await session.commit()
            done, author = True, draft.author
    if done and pressed.action is Action.CONFIRM_DELETE:
        media.remove_files(settings.media_dir, pressed.draft_id)
        if author and author.id != user.id and author.telegram_id:
            later(_tell_author(callback.bot, author.telegram_id, pressed.draft_id, title))
    await answer_press(callback, answer)


AUTHOR_PAUSES = (2, 10, 30, 120)


async def _tell_author(bot: Bot, chat_id: int, draft_id: int, title: str) -> None:
    """Editing an old card gives no notification, and the author would wait for an answer that has come."""
    text = (
        f"Чернетку №{draft_id} «{title}» адміністратор відхилив. На сайт вона не піде, "
        "текст і файли видалено. Можна надіслати статтю ще раз, це буде нова чернетка."
    )
    for pause in (*AUTHOR_PAUSES, 0):
        try:
            await bot.send_message(chat_id, text)
            return
        except TelegramForbiddenError:
            return  # the author has blocked the bot
        except TelegramAPIError as error:
            logger.warning("The author of draft %s was not told about the refusal: %s", draft_id, error)
        await asyncio.sleep(pause)


async def press_send_button(
    callback: CallbackQuery, callback_data: SendButton, sessions: Sessions, settings: Settings, user: User
) -> None:
    step = _ask if callback_data.action in CONFIRMATIONS else _confirm
    if callback_data.action in (Action.MORE, Action.BACK):
        step = _turn
    elif callback_data.action in (Action.REMOVE_LAST, Action.REMOVE_NAMELESS):
        step = _remove
    elif callback_data.action is Action.TAKE:
        step = _take_along
    await step(callback, callback_data, sessions, settings, user)


# Webhooks

MAX_HOOK_BUTTONS = 50


def _hook_button(
    label: str, action: HookAction, webhook: Webhook | None = None, style: ButtonStyle | None = None
) -> InlineKeyboardButton:
    data = HookButton(action=action, webhook_id=webhook.id if webhook else None).pack()
    return InlineKeyboardButton(text=label, callback_data=data, style=style)


async def _hook_list(session: AsyncSession, settings: Settings) -> tuple[str, InlineKeyboardMarkup]:
    webhooks = await hooks.list_active(session)
    lines = ["Адрес для програм ще немає. Через таку адресу інша програма може пропонувати статті."]
    if webhooks:
        lines = [plural(len(webhooks), "адреса працює.", "адреси працюють.", "адрес працює.")]
    for hook in webhooks:
        used = "Дописів ще не було"
        if hook.last_used_at:
            used = f"Останній допис {moment(hook.last_used_at, settings)}"
        lines += ["", bold(hook.name), used]
    rows = [[_hook_button(hook.name, HookAction.SHOW, hook)] for hook in webhooks[:MAX_HOOK_BUTTONS]]
    rows.append([_hook_button("Створити адресу", HookAction.NAME, style=ButtonStyle.PRIMARY)])
    return fit(lines), InlineKeyboardMarkup(inline_keyboard=rows)


async def _hook_page(
    session: AsyncSession, webhook: Webhook, settings: Settings
) -> tuple[str, InlineKeyboardMarkup]:
    total, published = await hooks.count_posts(session, webhook)
    created = f"Створено {webhook.created_at.astimezone(settings.tz):%d.%m.%Y}."
    posts = f"Дописів: {total}, з них на сайті {published}." if total else "Дописів ще не було."
    row = [
        _hook_button("Відкликати адресу", HookAction.REVOKE, webhook, ButtonStyle.DANGER),
        _hook_button("Назад", HookAction.LIST),
    ]
    return fit([bold(webhook.name), created, posts]), InlineKeyboardMarkup(inline_keyboard=[row])


async def _send_new_webhook(message: Message, session: AsyncSession, name: str, user: User) -> None:
    webhook, url = await hooks.create_webhook(session, name, await session.get(User, user.id))
    await session.commit()
    copy = InlineKeyboardButton(
        text="Скопіювати адресу", copy_text=CopyTextButton(text=url), style=ButtonStyle.PRIMARY
    )
    await message.answer(
        f"<b>Адреса для «{escape(webhook.name, quote=False)}» готова</b>\n"
        f"<tg-spoiler>{escape(url, quote=False)}</tg-spoiler>\n\n"
        "Збережіть її зараз: удруге показати не зможу. Нікому стороннім не передавайте: хто знає адресу, "
        "той може пропонувати статті. Відкликати її можна в /webhooks.",
        parse_mode=ParseMode.HTML,
        reply_markup=InlineKeyboardMarkup(inline_keyboard=[[copy]]),
    )


async def create_webhook(message: Message, command: CommandObject, sessions: Sessions, user: User) -> None:
    if not user.is_admin:
        raise DraftError(ONLY_ADMIN)
    if not command.args:
        await message.answer("Додайте назву: /webhook Новини партнерів")
        return
    async with sessions() as session:
        # Or the first message of the next article would name one more webhook.
        (await intake.state_of(session, user)).naming_webhook = False
        await _send_new_webhook(message, session, command.args, user)


async def _take_webhook_name(message: Message, sessions: Sessions, user: User) -> bool:
    """True when the message was the name of a new webhook and not a part of an article."""
    async with sessions() as session:
        state = await intake.state_of(session, user)
        if not state.naming_webhook or not user.is_admin:
            return False
        try:
            # Saved together with the webhook. After a refusal the next message is a name again.
            state.naming_webhook = False
            await _send_new_webhook(message, session, message.text, user)
        except HookError as error:
            raise HookError(f"{error} Надішліть іншу назву.") from None
    return True


async def list_webhooks(message: Message, sessions: Sessions, settings: Settings, user: User) -> None:
    if not user.is_admin:
        raise DraftError(ONLY_ADMIN)
    async with sessions() as session:
        text, keyboard = await _hook_list(session, settings)
    await message.answer(text, reply_markup=keyboard, parse_mode=ParseMode.HTML)


async def press_hook_button(
    callback: CallbackQuery,
    callback_data: HookButton,
    bot: Bot,
    sessions: Sessions,
    settings: Settings,
    user: User,
) -> None:
    if not user.is_admin:
        raise DraftError(ONLY_ADMIN)
    answer = None
    async with sessions() as session:
        match callback_data.action:
            case HookAction.NAME | HookAction.KEEP:
                state = await intake.state_of(session, user)
                state.naming_webhook = callback_data.action is HookAction.NAME
                if state.naming_webhook:
                    state.title_draft_id = None
                await session.commit()
            case HookAction.SHOW:
                webhook = await hooks.get_active(session, callback_data.webhook_id)
                text, keyboard = await _hook_page(session, webhook, settings)
            case HookAction.REVOKE:
                webhook = await hooks.revoke(session, callback_data.webhook_id)
                await session.commit()
                answer = f"Адреса «{webhook.name}» більше не діє."
                text, keyboard = await _hook_list(session, settings)
            case HookAction.LIST:
                text, keyboard = await _hook_list(session, settings)
    await answer_press(callback, answer)
    match callback_data.action:
        case HookAction.NAME:
            cancel = InlineKeyboardMarkup(inline_keyboard=[[_hook_button("Не створювати", HookAction.KEEP)]])
            prompt = "Як назвати адресу? Надішліть назву одним повідомленням, наприклад «Новини партнерів»."
            await bot.send_message(callback.from_user.id, prompt, reply_markup=cancel)
        case HookAction.KEEP:
            await _replace(callback, "Нову адресу не створено.")
        case _:
            await _replace(callback, text, keyboard)


async def old_button(callback: CallbackQuery) -> None:
    """A button from an older version of the bot. Without an answer it seems to have worked."""
    await answer_press(callback, "Ця кнопка вже не діє. Відкрийте список ще раз: /webhooks", alert=True)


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
    dispatcher.update.outer_middleware(access.WaitForDatabase())
    dispatcher.callback_query.outer_middleware(alarms.Answers())
    dispatcher.message.filter(F.chat.type == ChatType.PRIVATE)
    dispatcher.edited_message.filter(F.chat.type == ChatType.PRIVATE)
    dispatcher.callback_query.filter(F.message.chat.type == ChatType.PRIVATE)
    for observer in (dispatcher.message, dispatcher.edited_message, dispatcher.callback_query):
        observer.middleware(gate)

    dispatcher.message.register(greet, Command("start", "help"))
    dispatcher.message.register(list_drafts, Command("drafts"))
    dispatcher.message.register(list_published, Command("published"))
    dispatcher.message.register(create_webhook, Command("webhook"))
    dispatcher.message.register(list_webhooks, Command("webhooks"))
    dispatcher.message.register(unknown_command, _starts_with_command)
    dispatcher.message.register(take_message, ~SERVICE_MESSAGES)
    dispatcher.edited_message.register(take_edit)
    dispatcher.callback_query.register(access.decide, AccessButton.filter())
    dispatcher.callback_query.register(press_draft_button, DraftButton.filter())
    dispatcher.callback_query.register(press_send_button, SendButton.filter())
    dispatcher.callback_query.register(press_swap_button, SwapButton.filter())
    dispatcher.callback_query.register(press_hook_button, HookButton.filter())
    dispatcher.callback_query.register(old_button)
    dispatcher.error.register(refuse, ExceptionTypeFilter(DraftError, HookError))
    dispatcher.error.register(report)
    return dispatcher
