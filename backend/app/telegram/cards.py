"""The card under a person's messages: what the draft looks like now and what can be done with it."""

import hashlib
import json
import re
from dataclasses import astuple, dataclass
from datetime import datetime, timedelta
from enum import StrEnum
from html import escape

from aiogram.enums import ButtonStyle
from aiogram.filters.callback_data import CallbackData
from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup

from app.articles.assemble import Assembled, byline_of
from app.articles.models import BlockKind, Draft, MediaState, Status
from app.articles.publishing import page_url
from app.articles.service import media_pending, now
from app.articles.types import Article
from app.config import Settings
from app.users.models import User

# Telegram allows 4096. Lines are added whole, so that no HTML tag is cut in half.
MAX_CARD = 3900
# Under a picture Telegram allows 1024.
MAX_CAPTION = 1000
MEDIA_NAMES = {BlockKind.PHOTO: "фото", BlockKind.VIDEO: "відео"}


class Action(StrEnum):
    # These three only ask. Something happens after one of the next three.
    PUBLISH = "publish"
    SUBMIT = "submit"
    DELETE = "delete"
    CONFIRM_PUBLISH = "publish_yes"
    CONFIRM_SUBMIT = "submit_yes"
    CONFIRM_DELETE = "delete_yes"
    TITLE = "title"
    KEEP_TITLE = "keep_title"
    REMOVE_LAST = "remove_last"
    PREVIEW = "preview"
    WITHDRAW = "withdraw"
    MORE = "more"
    BACK = "back"
    OPEN = "open"


STYLES = {
    Action.PUBLISH: ButtonStyle.SUCCESS,
    Action.SUBMIT: ButtonStyle.SUCCESS,
    Action.CONFIRM_PUBLISH: ButtonStyle.SUCCESS,
    Action.CONFIRM_SUBMIT: ButtonStyle.SUCCESS,
    Action.DELETE: ButtonStyle.DANGER,
    Action.CONFIRM_DELETE: ButtonStyle.DANGER,
}
CONFIRMATIONS = {
    Action.PUBLISH: ("Так, опублікувати на сайті", Action.CONFIRM_PUBLISH),
    Action.SUBMIT: ("Так, надіслати на перевірку", Action.CONFIRM_SUBMIT),
    Action.DELETE: ("Так, видалити", Action.CONFIRM_DELETE),
}
# These say which version the card shows. New buttons under old words would hide a change.
VERSIONED = {*CONFIRMATIONS, Action.REMOVE_LAST, Action.MORE, Action.BACK}


class DraftButton(CallbackData, prefix="draft"):
    action: Action
    draft_id: int


class SendButton(CallbackData, prefix="send"):
    """A button that asks about a step that cannot be taken back, or confirms it.

    Not new fields of DraftButton: with them the buttons of older cards could not be read any more.
    """

    action: Action
    draft_id: int
    # What the card shows, see version_of.
    seen: str
    # The last event of the draft when the question was asked: one answer sends only once.
    event: int


@dataclass(frozen=True, slots=True)
class Card:
    text: str
    # The short form for a message with the picture of the page.
    caption: str
    keyboard: InlineKeyboardMarkup | None


Row = list[tuple[str, Action]]


def version_of(draft: Draft) -> str:
    """Another one as soon as anything that would be sent changes.

    `updated_at` cannot be used for this: it also moves when only the card is redrawn.
    """
    blocks = [
        (b.id, b.position, b.kind, b.text, b.continues, b.album, b.telegram_file_id, b.media_state)
        for b in draft.blocks
    ]
    content = json.dumps([draft.status, draft.title, draft.category, astuple(byline_of(draft)), blocks])
    return hashlib.sha256(content.encode()).hexdigest()[:10]


def button(label: str, action: Action, draft_id: int, seen: str = "", event: int = 0) -> InlineKeyboardButton:
    data: CallbackData = DraftButton(action=action, draft_id=draft_id)
    if seen:
        data = SendButton(action=action, draft_id=draft_id, seen=seen, event=event)
    return InlineKeyboardButton(text=label, callback_data=data.pack(), style=STYLES.get(action))


def _keyboard(rows: list[Row], draft: Draft) -> InlineKeyboardMarkup | None:
    seen = version_of(draft)
    buttons = [
        [button(label, action, draft.id, seen if action in VERSIONED else "") for label, action in row]
        for row in rows
        if row
    ]
    return InlineKeyboardMarkup(inline_keyboard=buttons) if buttons else None


def question(draft: Draft, action: Action, event: int) -> InlineKeyboardMarkup:
    label, confirm = CONFIRMATIONS[action]
    if action is Action.DELETE and draft.status is Status.REVIEW:
        label = "Так, відхилити"
    yes = button(label, confirm, draft.id, version_of(draft), event)
    no = button("Ні, назад", Action.BACK, draft.id, version_of(draft))
    # "No" stands where the pressed button was: a double tap must not send or delete anything.
    # "Delete" is the last button of a card, the others are the first.
    rows = [[yes], [no]] if action is Action.DELETE else [[no], [yes]]
    return InlineKeyboardMarkup(inline_keyboard=rows)


def _rows(draft: Draft, viewer: User, ready: bool) -> list[Row]:
    if draft.status is Status.COLLECTING:
        menu = _menu(draft, viewer)
        if not menu or not draft.blocks:
            return menu
        # The author can still change the text after a look at it. In review it stays as it is.
        publishes = viewer.is_admin and draft.author_id == viewer.id
        done = ("Опублікувати", Action.PUBLISH) if publishes else ("Надіслати на перевірку", Action.SUBMIT)
        return [[done] if ready else [], [("Переглянути", Action.PREVIEW), ("Ще", Action.MORE)]]
    if not viewer.is_admin:
        return []
    match draft.status:
        case Status.REVIEW:
            publish: Row = [("Опублікувати", Action.PUBLISH)] if ready else []
            look: Row = [("Уся стаття", Action.PREVIEW), ("Заголовок", Action.TITLE)]
            # Not beside "publish": "no" stands there during the question, and a double tap would reject.
            return [publish, look, [("Відхилити", Action.DELETE)]]
        case Status.PUBLISHED:
            return [[("Зняти з сайту", Action.WITHDRAW)]]
        case Status.FAILED:
            return [[("Повторити", Action.PUBLISH)], [("Повернути в чернетку", Action.WITHDRAW)]]
    return []


def _menu(draft: Draft, viewer: User) -> list[Row]:
    """What is behind the button "Ще"."""
    own = draft.author_id == viewer.id
    if draft.status is not Status.COLLECTING or not (own or viewer.is_admin):
        return []
    remove: Row = [("Прибрати останнє", Action.REMOVE_LAST)] if own and draft.blocks else []
    return [[("Змінити заголовок", Action.TITLE)], remove, [("Видалити", Action.DELETE)]]


def menu(draft: Draft, viewer: User) -> InlineKeyboardMarkup | None:
    rows = _menu(draft, viewer)
    # "Back" stands where "Ще" was: a double tap must not remove anything.
    return _keyboard([rows[0], [("Назад", Action.BACK)], *rows[1:]], draft) if rows else None


def offers(draft: Draft, viewer: User, action: Action) -> bool:
    """Whether the card of a complete draft has this button for this person."""
    rows = _rows(draft, viewer, True) + _menu(draft, viewer)
    return any(action is offered for row in rows for _, offered in row)


def shows_page(draft: Draft, viewer: User) -> bool:
    """A person who decides sees the page. A person who writes sees a card that is quick to redraw."""
    return draft.status is Status.REVIEW and viewer.is_admin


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


def moment(value: datetime, settings: Settings) -> str:
    local, today = value.astimezone(settings.tz), now().astimezone(settings.tz).date()
    names = {today: "сьогодні", today - timedelta(days=1): "учора"}
    day = names.get(local.date()) or f"{local:%d.%m.%Y}"
    return f"{day} {'об' if local.hour == 11 else 'о'} {local:%H:%M}"


def bold(text: str) -> str:
    return f"<b>{escape(text, quote=False)}</b>"


def title_of(assembled: Assembled, limit: int = 200) -> str:
    return cut(assembled.article.title, limit) or "Без заголовка"


def _listed(header: str, items: list[str], short: bool) -> list[str]:
    if not items:
        return []
    count, limit = (3, 120) if short else (6, 250)
    return ["", header, *(f"• {escape(cut(item, limit), quote=False)}" for item in items[:count])]


def _inside(article: Article) -> str:
    parts = [plural(article.words, "слово", "слова", "слів")]
    if article.photos:
        parts.append(f"{article.photos} фото")
    if article.videos:
        parts.append(f"{article.videos} відео")
    return ", ".join(parts)


def _remarks(draft: Draft, article: Article, short: bool = False) -> list[str]:
    """What is not finished or not right."""
    lines = []
    pending = sum(block.media_state is MediaState.PENDING for block in draft.blocks)
    if pending:
        lines.append(f"Ще обробляю {plural(pending, 'файл', 'файли', 'файлів')}, це займе трохи часу.")
    else:  # unfinished files are not counted yet, and the article may only seem empty
        lines += _listed("Заважає публікації:", article.problems, short)
    failed = [
        f"{block.file_name or MEDIA_NAMES[block.kind]}: {block.media_error}"
        for block in draft.blocks
        if block.media_state is MediaState.FAILED
    ]
    lines += _listed("Не вдалося обробити, стаття вийде без цього:", failed, short)
    return lines + _listed("Варто перевірити:", article.warnings, short)


def _escaped_source(draft: Draft) -> str:
    source = "невідомо хто"
    if draft.author:
        source = draft.author.name
    elif draft.webhook:
        source = f"вебхук «{draft.webhook.name}»"
    return escape(cut(source, 200), quote=False)


def _collecting(draft: Draft, assembled: Assembled, viewer: User) -> list[str]:
    if not draft.blocks:
        lines = [f"<b>Чернетка №{draft.id}</b>", "Тут ще порожньо. Надішліть текст, фото чи відео."]
        return [*lines, f"Заголовок: {escape(draft.title, quote=False)}"] if draft.title else lines
    article, own = assembled.article, draft.author_id == viewer.id
    lines = [bold(title_of(assembled)), f"Чернетка №{draft.id} · {_inside(article)}"]
    if not own:
        lines.append(f"Автор: {_escaped_source(draft)}")
    if own and not article.problems and not media_pending(draft):
        lines.append("Можна публікувати." if viewer.is_admin else "Можна надсилати на перевірку.")
    return lines + _remarks(draft, article)


def _in_review(draft: Draft, assembled: Assembled, viewer: User, short: bool) -> list[str]:
    article = assembled.article
    if not viewer.is_admin:
        lines = [bold(title_of(assembled)), f"Чернетка №{draft.id} на перевірці. Рішення за адміністратором."]
        return lines + _remarks(draft, article)
    lines = [f"<b>Чернетка №{draft.id} на перевірці</b>"]
    if not short:
        # The picture already shows both.
        lines += ["", bold(title_of(assembled))]
        lines += [escape(cut(article.lead, 300), quote=False), ""] if article.lead else [""]
    lines += [_inside(article), f"Пропонує: {_escaped_source(draft)}"]
    lines.append(f"Рубрика: {escape(cut(draft.category, 100), quote=False)}")
    lines.append(f"Підпис: {escape(cut(assembled.byline.name, 100), quote=False)}")
    return lines + _remarks(draft, article, short)


def _text(
    draft: Draft, assembled: Assembled, viewer: User, settings: Settings, short: bool = False
) -> list[str]:
    title = bold(title_of(assembled))
    match draft.status:
        case Status.DELETED:
            return [f"Чернетку №{draft.id} видалено."]
        case Status.COLLECTING:
            return _collecting(draft, assembled, viewer)
        case Status.REVIEW:
            return _in_review(draft, assembled, viewer, short)
        case Status.PUBLISHING:
            return [title, "Публікую…"]
        case Status.PUBLISHED:
            address = escape(page_url(settings, draft.slug), quote=False)
            return [title, f"Стаття на сайті: {address}"]
        case Status.FAILED:
            reason = escape(cut(draft.error or "Причина невідома.", 400 if short else 1000), quote=False)
            return [title, "Не вдалося опублікувати.", "", reason]


def fit(lines: list[str], limit: int = MAX_CARD) -> str:
    text = ""
    for line in lines:
        if len(text) + len(line) + 1 > limit:
            return text + "\n…"
        text += f"\n{line}" if text else line
    return text


def render(draft: Draft, assembled: Assembled, viewer: User, settings: Settings) -> Card:
    ready = bool(draft.blocks) and not media_pending(draft) and not assembled.article.problems
    return Card(
        fit(_text(draft, assembled, viewer, settings)),
        fit(_text(draft, assembled, viewer, settings, short=True), MAX_CAPTION),
        _keyboard(_rows(draft, viewer, ready), draft),
    )
