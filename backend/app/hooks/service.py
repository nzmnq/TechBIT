"""Webhooks: secret addresses through which programs suggest articles, like in Discord."""

import asyncio
import hashlib
import hmac
import math
import re
import secrets
import shutil
import unicodedata
import uuid
from collections import defaultdict, deque
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path
from typing import BinaryIO
from urllib.parse import unquote

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.articles import media, service
from app.articles.assemble import assemble
from app.articles.models import BlockKind, Draft, Status
from app.config import get_settings
from app.hooks.models import Webhook
from app.users.models import User

MAX_NAME = 80
RATE_LIMIT = 10
RATE_WINDOW = timedelta(minutes=1)
# Refused posts leave no drafts, so they are remembered here. The API is a single process.
_refused: defaultdict[uuid.UUID, deque[datetime]] = defaultdict(lambda: deque(maxlen=RATE_LIMIT))

# Code comes first: an attachment mentioned inside it is swallowed together with the code.
TOKEN = re.compile(
    r"""
    # a fenced block up to its closing fence or the end of the text
    ^[ \t>]*(?P<fence>`{3,}(?=[^`\n]*$)|~{3,}(?!~))[^\n]*
    (?:\n(?![ \t>]*(?P=fence)[`~]*[ \t]*$)[^\n]*)*
    (?:\n[ \t>]*(?P=fence)[`~]*[ \t]*$)?
    |
    # inline code; the length limit keeps the search fast on hostile input
    (?<![`\\])(?P<ticks>`+)(?!`)(?:(?!\n[ \t]*\n)[\s\S]){1,1000}?(?<!`)(?P=ticks)(?!`)
    |
    # ![caption](attachment://name.jpg)
    (?<!\\)!\[(?P<caption>(?:\\.|[^\[\]\\]|\[[^\[\]]*\])*)\]
    \(\s*(?:
        <attachment://(?P<quoted>[^<>\n]+)>
        | attachment://(?P<name>(?:[^\s()<>]|\([^\s()<>]*\))+)
    )(?:\s+"[^"]*")?\s*\)
    """,
    re.MULTILINE | re.VERBOSE,
)
LEADING_BLANK_LINES = re.compile(r"\A(?:[ \t]*\n)+")
PUNCTUATION = r"([!-/:-@\[-`{-~])"


class HookError(Exception):
    """A refusal with a text that can be shown to the person."""


@dataclass(frozen=True, slots=True)
class Post:
    content: str = ""
    username: str = ""
    title: str = ""
    category: str = ""


@dataclass(frozen=True, slots=True, eq=False)
class Upload:
    name: str
    kind: BlockKind
    file: BinaryIO
    size: int = 0


@dataclass(frozen=True, slots=True)
class Placed:
    """An uploaded file at its place in the article."""

    upload: Upload
    caption: str = ""


def _hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


async def create_webhook(session: AsyncSession, name: str, created_by: User | None) -> tuple[Webhook, str]:
    """Returns the webhook and its full address. The address cannot be read again later."""
    name = " ".join(name.split())
    if not name:
        raise HookError("Назва вебхука порожня.")
    if len(name) > MAX_NAME:
        raise HookError(f"Назва вебхука довша за {MAX_NAME} символів: зараз {len(name)}.")
    token = secrets.token_urlsafe(32)
    webhook = Webhook(name=name, token_hash=_hash(token), created_by_id=created_by.id if created_by else None)
    session.add(webhook)
    await session.flush()
    return webhook, f"{get_settings().api_url.rstrip('/')}/api/webhooks/{webhook.id}/{token}"


async def list_active(session: AsyncSession) -> list[Webhook]:
    query = select(Webhook).where(Webhook.revoked_at.is_(None)).order_by(Webhook.created_at, Webhook.id)
    return list(await session.scalars(query))


async def list_created_by(session: AsyncSession, user: User) -> list[Webhook]:
    """Addresses that still work. They do not depend on the role of the person who made them."""
    return [webhook for webhook in await list_active(session) if webhook.created_by_id == user.id]


async def get_active(session: AsyncSession, webhook_id: uuid.UUID | None) -> Webhook:
    webhook = await session.get(Webhook, webhook_id) if webhook_id else None
    if webhook is None or webhook.revoked_at:
        raise HookError("Такого вебхука немає або його вже вимкнено.")
    return webhook


async def count_posts(session: AsyncSession, webhook: Webhook) -> tuple[int, int]:
    """How many posts came through the address and how many of them are on the site now."""
    published = func.count().filter(Draft.status == Status.PUBLISHED)
    found = await session.execute(select(func.count(), published).where(Draft.webhook_id == webhook.id))
    total, on_site = found.one()
    return total, on_site


async def revoke(session: AsyncSession, webhook_id: uuid.UUID) -> Webhook:
    webhook = await get_active(session, webhook_id)
    webhook.revoked_at = service.now()
    return webhook


async def authenticate(
    session: AsyncSession, webhook_id: str, token: str, *, lock: bool = False
) -> Webhook | None:
    """None for every kind of a wrong address, so that the caller cannot tell them apart."""
    try:
        query = select(Webhook).where(Webhook.id == uuid.UUID(webhook_id))
    except ValueError:
        return None
    webhook = await session.scalar(query.with_for_update() if lock else query)
    if webhook is None or not hmac.compare_digest(webhook.token_hash, _hash(token)) or webhook.revoked_at:
        return None
    return webhook


def count_refusal(webhook: Webhook) -> None:
    _refused[webhook.id].append(service.now())


async def retry_after(session: AsyncSession, webhook: Webhook) -> int | None:
    """Seconds to wait when the webhook has used up its limit. Exact only while the webhook is locked."""
    now = service.now()
    recent = list(
        await session.scalars(
            select(Draft.created_at)
            .where(Draft.webhook_id == webhook.id, Draft.created_at > now - RATE_WINDOW)
            .order_by(Draft.created_at.desc())
            .limit(RATE_LIMIT)
        )
    )
    recent += [moment for moment in _refused[webhook.id] if moment > now - RATE_WINDOW]
    if len(recent) < RATE_LIMIT:
        return None
    oldest = sorted(recent)[-RATE_LIMIT]
    return max(1, math.ceil((oldest + RATE_WINDOW - now).total_seconds()))


def _key(name: str) -> str:
    # Discord replaces spaces the same way. NFC: macOS may send "й" and "ї" as two characters.
    return unicodedata.normalize("NFC", name).replace(" ", "_")


def _find(name: str, uploads: list[Upload]) -> Upload | None:
    keys = {_key(name), _key(unquote(name))}
    return next((upload for upload in uploads if _key(upload.name) in keys), None)


def _plain(caption: str) -> str:
    return " ".join(re.sub(rf"\\{PUNCTUATION}", r"\1", caption).split())


def split_content(content: str, uploads: list[Upload]) -> list[str | Placed]:
    """Cuts the text where it mentions attachments; files it does not mention go to the end."""
    parts: list[str | Placed] = []
    unused = list(uploads)
    start = 0
    for match in TOKEN.finditer(content):
        name = match["quoted"] or match["name"]
        if name is None:
            continue
        upload = _find(name, unused)
        if upload is None:
            if _find(name, uploads):
                raise HookError(f"Файл «{unquote(name)}» згадано в тексті більше разів, ніж надіслано.")
            raise HookError(f"У тексті згадано файл «{unquote(name)}», але його не надіслано.")
        unused.remove(upload)
        parts += [content[start : match.start()], Placed(upload, _plain(match["caption"]))]
        start = match.end()
    parts.append(content[start:])
    parts += [Placed(upload) for upload in unused]
    texts_cleaned = (
        LEADING_BLANK_LINES.sub("", part).rstrip() if isinstance(part, str) else part for part in parts
    )
    return [part for part in texts_cleaned if part]


def _save(folder: Path, uploads: list[Upload]) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    for number, upload in enumerate(uploads, 1):
        with (folder / f"in-{number}").open("wb") as target:
            shutil.copyfileobj(upload.file, target)


async def submit_post(
    session: AsyncSession, webhook: Webhook, post: Post, uploads: list[Upload], media_dir: Path
) -> tuple[Draft, str]:
    """Creates a draft in review and returns it with its title.

    Commits by itself: the files on the disk and the rows must appear or disappear together.
    """
    parts = split_content(post.content, uploads)
    if post.title:
        # Blocks hold Markdown and the title is plain text: "> 120 °C" must keep its first character.
        parts.insert(0, re.sub(PUNCTUATION, r"\\\1", post.title))
    if not any(isinstance(part, str) for part in parts):
        raise HookError("Додайте текст: у статті має бути хоча б заголовок (поле title або content).")
    if uploads:
        incoming = sum(upload.size for upload in uploads)
        await service.require_space(session, media_dir, webhook=webhook, incoming=incoming)

    draft = await service.create(
        session, webhook=webhook, byline=post.username or None, category=post.category or None
    )
    try:
        await asyncio.to_thread(_save, media_dir / str(draft.id), uploads)
        for part in parts:
            if isinstance(part, str):
                service.add_text(draft, part)
            else:
                service.add_media(
                    draft,
                    part.upload.kind,
                    caption=part.caption,
                    source_path=f"{draft.id}/in-{uploads.index(part.upload) + 1}",
                    file_name=part.upload.name,
                )
        await service.submit(session, draft)
        webhook.last_used_at = service.now()
        title = assemble(draft, media_dir).article.title
        await session.commit()
    except BaseException:
        await asyncio.to_thread(media.remove_files, media_dir, draft.id)
        raise
    return draft, title
