"""Shows a draft in the chat the way it will read on the site: texts and media in article order."""

import asyncio
import logging
import re
from collections.abc import Awaitable, Callable, Iterator
from dataclasses import dataclass
from pathlib import Path

from aiogram import Bot
from aiogram.exceptions import TelegramAPIError, TelegramForbiddenError, TelegramRetryAfter
from aiogram.types import FSInputFile

from app.articles.assemble import Assembled

logger = logging.getLogger(__name__)

MAX_TEXT = 4000
MAX_CAPTION = 1000
MEDIA = re.compile(r'!\[(?:[^\]\\]|\\.)*\]\((?P<url>[^\s)]+)(?:\s+"(?P<caption>(?:[^"\\]|\\.)*)")?\)')


@dataclass(frozen=True, slots=True)
class PreviewFile:
    source: Path
    caption: str

    @property
    def is_video(self) -> bool:
        return self.source.suffix == ".mp4"


def split_text(text: str, limit: int = MAX_TEXT) -> Iterator[str]:
    """Cuts at a paragraph, then at a line, then at a space, and only then inside a word."""
    while len(text) > limit:
        places = (text.rfind(separator, 1, limit) for separator in ("\n\n", "\n", " "))
        place = next((found for found in places if found > 0), limit)
        yield text[:place]
        text = text[place:].lstrip()
    if text:
        yield text


def parts_of(assembled: Assembled) -> Iterator[str | PreviewFile]:
    article = assembled.article
    sources = {file.name: file.source for file in assembled.files}
    texts = [part for part in (article.title, article.lead) if part]
    for paragraph in article.body.split("\n\n"):
        found = [MEDIA.fullmatch(line.strip()) for line in paragraph.strip().splitlines()]
        if not found or not all(found):
            texts.append(paragraph)
            continue
        yield from split_text("\n\n".join(texts))
        texts = []
        for match in found:
            source = sources.get(match["url"].rsplit("/", 1)[-1])
            if source:
                yield PreviewFile(source, re.sub(r"\\(.)", r"\1", match["caption"] or ""))
    yield from split_text("\n\n".join(texts))


async def _patiently(call: Callable[[], Awaitable[object]]) -> None:
    """A long article is many messages in a row, and Telegram may ask to slow down."""
    for _ in range(5):
        try:
            await call()
            return
        except TelegramRetryAfter as error:
            await asyncio.sleep(error.retry_after)
    await call()


async def send(bot: Bot, chat_id: int, assembled: Assembled) -> None:
    for part in parts_of(assembled):
        try:
            if isinstance(part, str):
                await _patiently(lambda text=part: bot.send_message(chat_id, text))
                continue
            method = bot.send_video if part.is_video else bot.send_photo
            file, caption = FSInputFile(part.source), part.caption[:MAX_CAPTION] or None
            await _patiently(lambda m=method, f=file, c=caption: m(chat_id, f, caption=c))
        except TelegramForbiddenError:
            return
        except (TelegramAPIError, OSError) as error:
            logger.warning("Preview part was not sent to chat %s: %s", chat_id, error)
            await bot.send_message(chat_id, "Цю частину не вдалося показати тут, але в статті вона є.")
