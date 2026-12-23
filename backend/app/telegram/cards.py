"""The card under a person's messages: what the draft looks like now and what can be done with it."""

import re
from dataclasses import dataclass
from enum import StrEnum
from html import escape

from aiogram.filters.callback_data import CallbackData
from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup

from app.articles.assemble import Assembled
from app.articles.models import BlockKind, Draft, MediaState, Status
from app.articles.publishing import page_url
from app.articles.service import media_pending
from app.articles.types import Article
from app.config import Settings
from app.users.models import User

# Telegram allows 4096. Lines are added whole, so that no HTML tag is cut in half.
MAX_CARD = 3900
MAX_LISTED = 6
MEDIA_NAMES = {BlockKind.PHOTO: "фото", BlockKind.VIDEO: "відео"}


class Action(StrEnum):
    PUBLISH = "publish"
    SUBMIT = "submit"
    TITLE = "title"
    KEEP_TITLE = "keep_title"
    REMOVE_LAST = "remove_last"
    DELETE = "delete"
    PREVIEW = "preview"
    WITHDRAW = "withdraw"


class DraftButton(CallbackData, prefix="draft"):
    action: Action
    draft_id: int


@dataclass(frozen=True, slots=True)
class Card:
    text: str
    keyboard: InlineKeyboardMarkup | None


Row = list[tuple[str, Action]]


def button(label: str, action: Action, draft_id: int) -> InlineKeyboardButton:
    data = DraftButton(action=action, draft_id=draft_id).pack()
    return InlineKeyboardButton(text=label, callback_data=data)


def _rows(draft: Draft, viewer: User, ready: bool) -> list[Row]:
    own = draft.author_id == viewer.id
    publish: Row = [("Опублікувати", Action.PUBLISH)] if ready else []
    title = ("Заголовок", Action.TITLE)
    if draft.status is Status.COLLECTING and own:
        first: Row = publish
        if not viewer.is_admin:
            first = [("Надіслати на перевірку", Action.SUBMIT)] if ready else []
        second: Row = [title, ("Прибрати останнє", Action.REMOVE_LAST)] if draft.blocks else [title]
        return [first, second, [("Видалити", Action.DELETE)]]
    if not viewer.is_admin:
        return []
    look: Row = [("Переглянути", Action.PREVIEW), title]
    match draft.status:
        case Status.COLLECTING:
            # The author can still change the text after the preview. In review it stays as it is.
            submit: Row = [("Надіслати на перевірку", Action.SUBMIT)] if ready else []
            return [submit, look, [("Видалити", Action.DELETE)]]
        case Status.REVIEW:
            return [publish, look, [("Відхилити", Action.DELETE)]]
        case Status.PUBLISHED:
            return [[("Зняти з сайту", Action.WITHDRAW)]]
        case Status.FAILED:
            return [[("Повторити", Action.PUBLISH)], [("Повернути в чернетку", Action.WITHDRAW)]]
    return []


def offers(draft: Draft, viewer: User, action: Action) -> bool:
    """Whether the card of a complete draft has this button for this person."""
    return any(action is offered for row in _rows(draft, viewer, True) for _, offered in row)


def plural(count: int, one: str, few: str, many: str) -> str:
    if count % 10 == 1 and count % 100 != 11:
        return f"{count} {one}"
    if count % 10 in (2, 3, 4) and count % 100 not in (12, 13, 14):
        return f"{count} {few}"
    return f"{count} {many}"


def cut(text: str, limit: int) -> str:
    text = " ".join(text.split())
    if len(text) <= limit:
        return text
    return re.sub(r"\s+\S*$", "", text[:limit]).rstrip(" ,;:") + "…"


def _listed(header: str, items: list[str]) -> list[str]:
    if not items:
        return []
    shown = [f"• {escape(cut(item, 250), quote=False)}" for item in items[:MAX_LISTED]]
    return ["", header, *shown]


def _inside(article: Article) -> str:
    parts = [plural(article.words, "слово", "слова", "слів")]
    if article.photos:
        parts.append(f"{article.photos} фото")
    if article.videos:
        parts.append(f"{article.videos} відео")
    return "Усередині: " + ", ".join(parts)


def _contents(draft: Draft, assembled: Assembled) -> list[str]:
    article = assembled.article
    lines = [f"<b>{escape(cut(article.title, 200) or 'Без заголовка', quote=False)}</b>"]
    if article.lead:
        lines.append(escape(cut(article.lead, 300), quote=False))
    lines += ["", _inside(article), f"Рубрика: {escape(cut(draft.category, 100), quote=False)}"]
    lines.append(f"Підпис: {escape(cut(assembled.byline.name, 100), quote=False)}")
    pending = sum(block.media_state is MediaState.PENDING for block in draft.blocks)
    if pending:
        lines.append(f"Ще обробляю {plural(pending, 'файл', 'файли', 'файлів')}, це займе трохи часу.")
    failed = [
        f"{block.file_name or MEDIA_NAMES[block.kind]}: {block.media_error}"
        for block in draft.blocks
        if block.media_state is MediaState.FAILED
    ]
    lines += _listed("Не вдалося обробити, стаття вийде без цього:", failed)
    if not pending:  # unfinished files are not counted yet, and the article may only seem empty
        lines += _listed("Заважає публікації:", article.problems)
    lines += _listed("Варто перевірити:", article.warnings)
    return lines


def _suggested_by(draft: Draft) -> str:
    if draft.author:
        return draft.author.name
    return f"вебхук «{draft.webhook.name}»" if draft.webhook else "невідомо хто"


def _text(draft: Draft, assembled: Assembled, viewer: User, settings: Settings) -> list[str]:
    name = f"Чернетка №{draft.id}"
    title = escape(cut(assembled.article.title, 200) or "Без заголовка", quote=False)
    match draft.status:
        case Status.DELETED:
            return [f"Чернетку №{draft.id} видалено."]
        case Status.COLLECTING if not draft.blocks:
            lines = [f"<b>{name}</b>", "Тут ще порожньо. Надішліть текст, фото чи відео."]
            return [*lines, f"Заголовок: {escape(draft.title, quote=False)}"] if draft.title else lines
        case Status.COLLECTING:
            owner = [] if draft.author_id == viewer.id else [f"Автор: {_escaped_source(draft)}"]
            return [name, *owner, "", *_contents(draft, assembled)]
        case Status.REVIEW if viewer.is_admin:
            source = f"Пропонує: {_escaped_source(draft)}"
            return [f"{name} на перевірці", source, "", *_contents(draft, assembled)]
        case Status.REVIEW:
            return [f"{name} на перевірці. Рішення за адміністратором.", "", *_contents(draft, assembled)]
        case Status.PUBLISHING:
            return [f"<b>{title}</b>", "Публікую…"]
        case Status.PUBLISHED:
            address = escape(page_url(settings, draft.slug), quote=False)
            return [f"<b>{title}</b>", f"Стаття на сайті: {address}"]
        case Status.FAILED:
            reason = escape(cut(draft.error or "Причина невідома.", 1000), quote=False)
            return [f"<b>{title}</b>", "Не вдалося опублікувати.", "", reason]


def _escaped_source(draft: Draft) -> str:
    return escape(cut(_suggested_by(draft), 200), quote=False)


def _fit(lines: list[str]) -> str:
    text = ""
    for line in lines:
        if len(text) + len(line) > MAX_CARD:
            return text + "\n…"
        text += f"\n{line}" if text else line
    return text


def render(draft: Draft, assembled: Assembled, viewer: User, settings: Settings) -> Card:
    ready = bool(draft.blocks) and not media_pending(draft) and not assembled.article.problems
    rows = [
        [button(label, action, draft.id) for label, action in row]
        for row in _rows(draft, viewer, ready)
        if row
    ]
    keyboard = InlineKeyboardMarkup(inline_keyboard=rows) if rows else None
    return Card(_fit(_text(draft, assembled, viewer, settings)), keyboard)
