"""Turns messages of one person into the parts of their open draft."""

import math
import re
from dataclasses import dataclass
from io import BytesIO
from pathlib import Path

from aiogram import Bot
from aiogram.exceptions import TelegramAPIError
from aiogram.types import Message
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.articles import media, service
from app.articles.compose import has_own_title
from app.articles.models import Block, BlockKind, Draft, MediaState, Status
from app.articles.service import DraftError
from app.config import Settings
from app.db import Sessions
from app.telegram.cards import Action, offers
from app.telegram.markdown import to_markdown
from app.telegram.models import ChatState
from app.users.models import User

# Telegram does not give bigger files to bots.
MAX_FILE = 20 * 1024 * 1024
MAX_TEXT_FILE = 1024 * 1024
TEXT_FILES = (".md", ".txt")
MAX_VISIBLE_CAPTION = 200
# Telegram cuts a long text at 4096 characters or at a space a little before that.
FULL_MESSAGE = 3900
# The title of a text that has come already. A caption may stand above it.
OWN_TITLE = re.compile(r"^#[^\S\n]+\S", re.MULTILINE)

UNSUPPORTED = "Такого в статтю додати не можна. Підходять текст, фото, відео, GIF і файли .md або .txt."


@dataclass(frozen=True, slots=True)
class Media:
    kind: BlockKind
    file_id: str
    file_name: str | None
    size: int


@dataclass(frozen=True, slots=True)
class Content:
    """What one message brings: a media file with an optional caption, or article text."""

    media: Media | None
    # Markdown.
    text: str
    # The same caption without formatting, for the line under a picture.
    caption: str = ""
    # A Markdown file that begins with "# Title": it may be a whole new article.
    titled: bool = False


def _too_big(kind: BlockKind, size: int) -> DraftError:
    megabytes = math.ceil(size / 1024 / 1024)
    start = f"Файл важить {megabytes} МБ, а Telegram віддає ботам файли лише до 20 МБ. "
    if kind is BlockKind.PHOTO:
        return DraftError(start + "Надішліть його як звичайне фото, а не файлом.")
    return DraftError(start + "Надішліть його як звичайне відео, зі стисненням, або обріжте.")


def _media_of(message: Message) -> Media | None:
    kind, name = BlockKind.VIDEO, None
    if message.photo:
        kind, file = BlockKind.PHOTO, max(message.photo, key=lambda size: size.width * size.height)
    # A GIF comes both as an animation and as a document.
    elif file := message.video or message.animation:
        name = file.file_name
    elif message.video_note:
        file = message.video_note
    elif message.document:
        file = message.document
        kind, name = media.kind_of(file.file_name, file.mime_type), file.file_name
        if kind is None:
            return None
    else:
        return None
    if (file.file_size or 0) > MAX_FILE:
        raise _too_big(kind, file.file_size)
    return Media(kind, file.file_id, name, file.file_size or 0)


async def _text_file(message: Message, bot: Bot) -> str | None:
    document = message.document
    suffix = Path(document.file_name or "").suffix.lower() if document else ""
    if suffix not in TEXT_FILES:
        return None
    if (document.file_size or 0) > MAX_TEXT_FILE:
        raise DraftError("Текстовий файл завеликий: можна до 1 МБ.")
    try:
        data = await bot.download(document, BytesIO())
        text = data.read().decode("utf-8-sig")
    except UnicodeDecodeError:
        raise DraftError("Не вдалося прочитати файл. Збережіть його в кодуванні UTF-8.") from None
    except (TelegramAPIError, OSError, TimeoutError):
        raise DraftError("Не вдалося отримати файл з Telegram. Надішліть його ще раз.") from None
    text = text.replace("\r\n", "\n").replace("\0", "").strip()
    service.require_length(len(text))
    return text if suffix == ".md" else to_markdown(text, None)


async def read(message: Message, bot: Bot) -> Content:
    if message.text:
        return Content(None, to_markdown(message.text, message.entities))
    caption = to_markdown(message.caption, message.caption_entities) if message.caption else ""
    if (text := await _text_file(message, bot)) is not None:
        titled = message.document.file_name.lower().endswith(".md") and has_own_title(text)
        return Content(None, "\n\n".join(part for part in (caption, text) if part), titled=titled)
    file = _media_of(message)
    if file is None:
        raise DraftError(UNSUPPORTED)
    return Content(file, caption, message.caption or "")


async def state_of(session: AsyncSession, user: User) -> ChatState:
    state = await session.get(ChatState, user.id)
    if state is None:
        state = ChatState(user_id=user.id)
        session.add(state)
    return state


def write_into(state: ChatState, draft_id: int | None) -> None:
    """The next message goes into this draft, or begins a new one.

    Also when a title or a name was asked for earlier: the person may have forgotten about it.
    """
    state.open_draft_id = draft_id
    state.title_draft_id, state.naming_webhook = None, False


async def started(session: AsyncSession, user: User) -> Draft | None:
    """The draft where the messages of this person go now, if there is anything in it."""
    state = await session.get(ChatState, user.id)
    if state is None or state.open_draft_id is None:
        return None
    draft = await service.get(session, state.open_draft_id)
    return draft if draft.status is Status.COLLECTING and (draft.blocks or draft.title) else None


async def _open_draft(session: AsyncSession, state: ChatState, author: User) -> Draft:
    if state.open_draft_id:
        draft = await service.get(session, state.open_draft_id, lock=True)
        if draft.status is Status.COLLECTING:
            return draft
    draft = await service.create(session, author=author)
    state.open_draft_id = draft.id
    return draft


async def _place_for(
    session: AsyncSession, state: ChatState, author: User, content: Content, album: str | None
) -> tuple[Draft, list[str | None]]:
    """The draft for what has come. The second result is files to delete after the commit."""
    draft = await _open_draft(session, state, author)
    same = [block for block in draft.blocks if album and block.album == album]
    if any(block.kind is BlockKind.TEXT and OWN_TITLE.search(block.text) for block in same):
        same = []  # two articles in one album
    if not content.titled or not (draft.title or len(same) < len(draft.blocks)):
        return draft, []
    # A forgotten draft must not take in a new article: they stay apart until the author answers.
    draft, files = await service.set_apart(session, draft, same)
    write_into(state, draft.id)
    return draft, files


def _message_length(markdown: str) -> int:
    """About how long the message was before it became Markdown.

    Only the result is stored, so everything the conversion may add is taken away: link addresses,
    formatting marks, escapes and the second newline between paragraphs.
    """
    text = re.sub(r"\]\([^)\s]*\)", "", markdown)
    text = re.sub(r"\\(?=[^\w\s])|[*~`\[\]]|^(?:>|#+) ?", "", text, flags=re.MULTILINE)
    return len(re.sub(r"\n+", "\n", text))


def _continues(draft: Draft, message: Message) -> bool:
    if not draft.blocks:
        return False
    last = draft.blocks[-1]
    return (
        last.kind is BlockKind.TEXT
        and (last.telegram_chat_id, last.telegram_message_id) == (message.chat.id, message.message_id - 1)
        # The upper limit leaves out .md and .txt files: nothing cuts them.
        and FULL_MESSAGE <= _message_length(last.text) <= 4096
    )


async def _blocks_of(session: AsyncSession, message: Message) -> list[Block]:
    query = select(Block).where(
        Block.telegram_chat_id == message.chat.id, Block.telegram_message_id == message.message_id
    )
    return list(await session.scalars(query.order_by(Block.id)))


async def _take_title(session: AsyncSession, state: ChatState, author: User, title: str) -> None:
    draft = await service.get(session, state.title_draft_id, lock=True)
    try:
        await service.set_title(session, draft, title, author)
    except DraftError as error:
        if offers(draft, author, Action.TITLE):
            raise DraftError(f"{error} Надішліть інший заголовок.") from None
        state.title_draft_id = None
        await session.commit()
        raise
    state.title_draft_id = None


def _add(draft: Draft, content: Content, message: Message) -> None:
    source, album = (message.chat.id, message.message_id), message.media_group_id
    if content.media is None:
        continues = _continues(draft, message)
        service.add_text(draft, content.text, album=album, continues=continues, telegram=source)
        return
    caption = content.caption.strip()
    under_picture = (
        len(caption) <= MAX_VISIBLE_CAPTION
        and "\n" not in caption
        and any(block.kind is BlockKind.TEXT for block in draft.blocks)
    )
    service.add_media(
        draft,
        content.media.kind,
        caption=caption if under_picture else "",
        album=album,
        telegram=source,
        telegram_file_id=content.media.file_id,
        file_name=content.media.file_name,
    )
    if caption and not under_picture:
        service.add_text(draft, content.text, album=album, telegram=source)


async def accept(message: Message, bot: Bot, sessions: Sessions, settings: Settings, user: User) -> None:
    content, left = await read(message, bot), []
    async with sessions() as session:
        # Telegram repeats the last messages when the bot was stopped before confirming them.
        if await _blocks_of(session, message):
            return
        author = await session.get(User, user.id)
        state = await state_of(session, author)
        if message.text and state.title_draft_id:
            await _take_title(session, state, author, message.text)
        elif content.media or content.text:
            if content.media:
                await service.require_space(
                    session, settings.media_dir, author=author, incoming=content.media.size
                )
            draft, left = await _place_for(session, state, author, content, message.media_group_id)
            _add(draft, content, message)
        else:
            raise DraftError("У цьому файлі немає тексту.")
        await session.commit()
    media.remove_file(settings.media_dir, *left)


def _closed(draft: Draft, user: User) -> str:
    match draft.status:
        case Status.REVIEW:
            return (
                "Стаття вже на перевірці, тому ця зміна до неї не потрапила. "
                "Щоб змінити текст, попросіть адміністратора відхилити чернетку й надішліть статтю ще раз."
            )
        case Status.PUBLISHING:
            return "Стаття саме публікується, тому ця зміна до неї не потрапила."
        case Status.PUBLISHED if user.is_admin:
            return (
                "Стаття вже на сайті, тому ця зміна до неї не потрапила. Натисніть «Зняти з сайту» "
                "на картці, відредагуйте повідомлення ще раз і опублікуйте статтю знову."
            )
        case Status.PUBLISHED:
            return (
                "Стаття вже на сайті, тому ця зміна до неї не потрапила. "
                "Попросіть адміністратора зняти її з сайту, а тоді відредагуйте повідомлення ще раз."
            )
        case Status.FAILED:
            return (
                "Публікація зупинилася з помилкою, тому ця зміна до статті не потрапила. "
                "Спершу адміністратор має повернути її в чернетку."
            )
        case _:
            return "Цю чернетку видалено, тому зміна нічого не оновила. Надішліть текст новим повідомленням."


async def revise(message: Message, bot: Bot, sessions: Sessions, user: User) -> str | None:
    """Apply an edited message. Returns what to answer when it changed nothing."""
    async with sessions() as session:
        known = await _blocks_of(session, message)
        if not known:
            # A live location also comes here, as an edited message every few seconds.
            if message.text or message.caption:
                return "Це повідомлення не входить до чернетки, тому зміна нічого не оновила."
            return None
        draft = await service.get(session, known[0].draft_id)
        if draft.status is not Status.COLLECTING:
            return _closed(draft, user)
    content = await read(message, bot)
    async with sessions() as session:
        blocks = await _blocks_of(session, message)
        has_text = any(block.kind is BlockKind.TEXT for block in blocks)
        value = content.text if has_text else " ".join(content.caption.split())
        if await service.edit_text(session, message.chat.id, message.message_id, value) is None:
            return None
        file = next((block for block in blocks if block.kind is not BlockKind.TEXT), None)
        if file and content.media and content.media.file_id != file.telegram_file_id:
            # The person replaced the picture itself: the worker takes the new one.
            file.kind = content.media.kind
            file.telegram_file_id = content.media.file_id
            file.file_name = content.media.file_name
            file.media_state = MediaState.PENDING
            file.media_error = None
            file.media_attempts = 0
        await session.commit()
    return None


async def resume(session: AsyncSession, draft: Draft, actor: User) -> str:
    """Make a draft that came back open again for its author. Returns a remark for the actor."""
    if draft.status is not Status.COLLECTING or draft.author is None:
        return ""
    state = await state_of(session, draft.author)
    if state.open_draft_id and state.open_draft_id != draft.id:
        current = await service.get(session, state.open_draft_id, lock=True)
        if current.status is Status.COLLECTING:
            if current.blocks or current.title:
                own = draft.author_id == actor.id
                return f" Нові повідомлення й далі йдуть у чернетку №{current.id}." if own else ""
            await service.delete(session, current, draft.author)
    state.open_draft_id = draft.id
    return ""
