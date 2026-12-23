"""POST /api/webhooks/{id}/{token}: takes JSON or a form with files, like Discord does."""

import asyncio
import json
import logging
import re
import uuid
from collections import defaultdict
from collections.abc import AsyncGenerator, AsyncIterator, Mapping
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any
from urllib.parse import unquote

from fastapi import APIRouter, HTTPException, Request
from sqlalchemy.ext.asyncio import AsyncSession
from starlette.datastructures import UploadFile
from starlette.formparsers import MultiPartException, MultiPartParser
from starlette.requests import ClientDisconnect

from app.articles import media
from app.articles import service as articles
from app.articles.service import DraftError
from app.db import Sessions
from app.hooks import service
from app.hooks.models import Webhook
from app.hooks.service import HookError, Post, Upload

MB = 1024 * 1024
MAX_FILES = 20
MAX_FIELDS = 20
MAX_FILE = 50 * MB
MAX_TOTAL = 120 * MB
# Text alone. JSON may spend 6 bytes on a letter (\u0456), and Discord clients add fields we ignore.
MAX_TEXT = 2 * MB
# At a time from one webhook. Each may keep MAX_TOTAL on the disk until it is complete.
MAX_UPLOADS = 2
TURN_TIMEOUT = 10  # seconds to wait until an earlier upload ends
READ_TIMEOUT = 300  # enough for MAX_TOTAL at 4 Mbit/s
FIELD_LIMITS = {"content": 100_000, "username": 80, "title": 120, "category": 60}

NOT_FOUND = "Такої адреси немає."
TOO_LARGE = f"Запит завеликий: разом до {MAX_TOTAL // MB} МБ, один файл до {MAX_FILE // MB} МБ."

router = APIRouter()

# In memory: the API is a single process.
_turns: defaultdict[uuid.UUID, asyncio.Semaphore] = defaultdict(lambda: asyncio.Semaphore(MAX_UPLOADS))


class HideToken(logging.Filter):
    """Keeps the secret part of webhook addresses out of the server log."""

    # Decoded first: the server logs the path as it was sent, where any letter may be %-encoded.
    ADDRESS = re.compile(r"/api/webhooks/+([0-9a-f-]{36}(?=/))?", re.IGNORECASE)

    def _hide(self, value: object) -> object:
        found = self.ADDRESS.search(unquote(value)) if isinstance(value, str) else None
        return f"/api/webhooks/{found[1] or '***'}/***" if found else value

    def filter(self, record: logging.LogRecord) -> bool:
        if isinstance(record.args, tuple):
            record.args = tuple(self._hide(value) for value in record.args)
        return True


async def _limited(stream: AsyncGenerator[bytes], limit: int) -> AsyncGenerator[bytes]:
    received = 0
    async for chunk in stream:
        received += len(chunk)
        if received > limit:
            raise HTTPException(413, TOO_LARGE)
        yield chunk


def _parse_json(data: str | bytes) -> dict[str, Any]:
    try:
        value = json.loads(data)
    except (ValueError, RecursionError):
        raise HTTPException(400, "Не вдалося прочитати JSON: перевірте лапки, коми та кодування.") from None
    if not isinstance(value, dict):
        raise HTTPException(422, "JSON має бути об'єктом з полем content.")
    return value


def _file_name(upload: UploadFile) -> str:
    name = "".join(char for char in upload.filename or "" if char.isprintable())
    return name.replace("\\", "/").rpartition("/")[2] or "без назви"


async def _parse_form(request: Request, stream: AsyncGenerator[bytes]) -> tuple[dict[str, Any], list[Upload]]:
    parser = MultiPartParser(
        request.headers, stream, max_files=MAX_FILES, max_fields=MAX_FIELDS, max_part_size=MAX_TEXT
    )
    try:
        form = await parser.parse()
    except MultiPartException as error:
        if error.message.startswith("Too many files"):
            raise HTTPException(413, f"Забагато файлів: можна до {MAX_FILES}.") from None
        raise HTTPException(400, "Не вдалося прочитати форму multipart/form-data.") from None

    fields: dict[str, Any] = {}
    uploads: list[Upload] = []
    for name, value in form.multi_items():
        if isinstance(value, str):
            fields[name] = value
            continue
        file_name = _file_name(value)
        kind = media.kind_of(file_name, value.content_type)
        if kind is None:
            raise HTTPException(415, f"Файл «{file_name}» не підходить: можна лише фото та відео.")
        if value.size > MAX_FILE:
            raise HTTPException(413, f"Файл «{file_name}» завеликий: можна до {MAX_FILE // MB} МБ.")
        if not value.size:
            raise HTTPException(422, f"Файл «{file_name}» порожній.")
        uploads.append(Upload(file_name, kind, value.file, value.size))
    if "payload_json" in fields:
        fields |= _parse_json(fields.pop("payload_json"))
    return fields, uploads


def _content_type(request: Request) -> str:
    return request.headers.get("content-type", "").partition(";")[0].strip().lower()


async def _read(request: Request) -> tuple[dict[str, Any], list[Upload]]:
    content_type = _content_type(request)
    if content_type not in ("application/json", "multipart/form-data"):
        raise HTTPException(415, "Надішліть application/json або multipart/form-data.")
    # The form itself (names, boundaries, texts) does not count as files.
    limit = MAX_TEXT if content_type == "application/json" else MAX_TOTAL + MAX_TEXT
    length = request.headers.get("content-length", "")
    if length.isdecimal() and int(length) > limit:
        raise HTTPException(413, TOO_LARGE)
    stream = _limited(request.stream(), limit)
    try:
        if content_type == "application/json":
            return _parse_json(b"".join([chunk async for chunk in stream])), []
        return await _parse_form(request, stream)
    except ClientDisconnect:
        raise HTTPException(400, "Запит обірвався.") from None


def _post(fields: Mapping[str, Any]) -> tuple[Post, list[str]]:
    values = {}
    for name, limit in FIELD_LIMITS.items():
        value = fields.get(name)
        if value is None:
            continue
        if not isinstance(value, str):
            raise HTTPException(422, f"Поле {name} має бути рядком.")
        try:
            value.encode()
        except UnicodeEncodeError:
            value = "\0"
        # PostgreSQL cannot store either of these.
        if "\0" in value:
            raise HTTPException(422, f"Поле {name} містить недопустимі символи.")
        value = value.replace("\r\n", "\n").strip() if name == "content" else " ".join(value.split())
        if len(value) > limit:
            raise HTTPException(422, f"Поле {name} довше за {limit} символів: зараз {len(value)}.")
        values[name] = value
    ignored = [name.encode(errors="replace").decode() for name in fields if name not in FIELD_LIMITS]
    return Post(**values), ignored


async def _admit(session: AsyncSession, webhook_id: str, token: str, *, lock: bool = False) -> Webhook:
    webhook = await service.authenticate(session, webhook_id, token, lock=lock)
    if webhook is None:
        raise HTTPException(404, NOT_FOUND)
    if seconds := await service.retry_after(session, webhook):
        raise HTTPException(
            429,
            f"Забагато дописів: можна до {service.RATE_LIMIT} за хвилину. Спробуйте за {seconds} с.",
            headers={"Retry-After": str(seconds)},
        )
    return webhook


@asynccontextmanager
async def _turn(webhook: Webhook) -> AsyncIterator[None]:
    turns = _turns[webhook.id]
    try:
        async with asyncio.timeout(TURN_TIMEOUT):
            await turns.acquire()
    except TimeoutError:
        raise HTTPException(
            429,
            f"На цю адресу вже надходять {MAX_UPLOADS} дописи, більше одночасно не можна. "
            "Дочекайтеся, поки вони завершаться.",
            headers={"Retry-After": str(TURN_TIMEOUT)},
        ) from None
    try:
        yield
    finally:
        turns.release()


@router.post("/api/webhooks/{webhook_id}/{token}", status_code=202)
async def receive(webhook_id: str, token: str, request: Request) -> dict[str, Any]:
    sessions, media_dir = request.app.state.sessions, request.app.state.settings.media_dir
    # Before the body: strangers must not make the server read 120 MB.
    async with sessions() as session:
        webhook = await _admit(session, webhook_id, token)
    async with _turn(webhook):
        try:
            return await _take(webhook_id, token, request, sessions, media_dir)
        except Exception as error:
            # An answer about the limit itself must not make the wait longer.
            if getattr(error, "status_code", None) != 429:
                service.count_refusal(webhook)
            raise


async def _take(
    webhook_id: str, token: str, request: Request, sessions: Sessions, media_dir: Path
) -> dict[str, Any]:
    if _content_type(request) == "multipart/form-data":
        async with sessions() as session:
            webhook = await _admit(session, webhook_id, token)
            try:
                await articles.require_space(session, media_dir, webhook=webhook)
            except DraftError as error:
                raise HTTPException(422, str(error)) from None
    try:
        async with asyncio.timeout(READ_TIMEOUT):
            fields, uploads = await _read(request)
    except TimeoutError:
        raise HTTPException(
            408,
            f"Допис надходив довше за {READ_TIMEOUT // 60} хв, тому його не прийнято. "
            "Надішліть менші файли або скористайтеся швидшим зв'язком.",
            headers={"Connection": "close"},
        ) from None
    try:
        post, ignored = _post(fields)
        if not post.content and not uploads:
            raise HTTPException(422, "Додайте поле content з текстом статті.")
        async with sessions() as session:
            # The lock makes simultaneous calls count each other's drafts.
            webhook = await _admit(session, webhook_id, token, lock=True)
            draft, title = await service.submit_post(session, webhook, post, uploads, media_dir)
    except (HookError, DraftError) as error:
        raise HTTPException(422, str(error)) from None
    finally:
        for upload in uploads:
            upload.file.close()
    return {"id": draft.id, "status": draft.status, "title": title, "ignored": ignored}
