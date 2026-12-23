"""Puts articles on the site and takes them off."""

import asyncio
import html
import logging
import re
import shutil
from datetime import datetime
from itertools import count
from pathlib import Path
from typing import Protocol

import httpx
from sqlalchemy import select

from app.articles import service
from app.articles.assemble import assemble
from app.articles.compose import render_file
from app.articles.media import replacing
from app.articles.models import Draft, Status
from app.articles.service import DraftError
from app.articles.slug import slugify
from app.articles.types import Package
from app.config import Settings
from app.db import Sessions
from app.users.models import User

logger = logging.getLogger(__name__)

SLUG = re.compile(r"[a-z0-9]+(-[a-z0-9]+)*")
# Leaves room in Draft.slug for a number at the end.
MAX_SLUG = 90

# A development server compiles the page on the first request, which takes a while.
PAGE_DEADLINE = 90.0
PAGE_TIMEOUT = 60.0
PAGE_INTERVAL = 2.0

NOT_CONFIGURED = "Публікацію на цій машині не налаштовано."


class PublishError(Exception):
    """The article did not get to the site. The text can be shown to the person."""


class Publisher(Protocol):
    async def taken(self, slug: str) -> bool:
        """Whether the site already has an article with this address."""

    async def publish(self, package: Package) -> None:
        """Adds the article or replaces it."""

    async def remove(self, slug: str) -> None:
        """No error when there is no such article."""


class LocalSite:
    """A copy of the site on the same machine: articles are files in its folders.

    The site may read the folders at any moment, so a file gets its name only when it is complete.
    Temporary names do not end in .md or .mdx: the site takes every such file for an article.
    """

    def __init__(self, articles_dir: Path, media_dir: Path):
        self.articles_dir = articles_dir
        self.media_dir = media_dir

    async def taken(self, slug: str) -> bool:
        article, handwritten, _ = self._paths(slug)
        return await asyncio.to_thread(lambda: article.exists() or handwritten.exists())

    async def publish(self, package: Package) -> None:
        await asyncio.to_thread(self._publish, package)

    async def remove(self, slug: str) -> None:
        await asyncio.to_thread(self._remove, slug)

    def _paths(self, slug: str) -> tuple[Path, Path, Path]:
        """Our article, an article written by hand with the same address, the media folder."""
        if not SLUG.fullmatch(slug):
            raise ValueError(f"not a safe address: {slug!r}")
        return self.articles_dir / f"{slug}.md", self.articles_dir / f"{slug}.mdx", self.media_dir / slug

    def _publish(self, package: Package) -> None:
        article, handwritten, media = self._paths(package.slug)
        if handwritten.exists():
            raise PublishError(f"На сайті вже є інша стаття з адресою {package.slug}.")
        if package.files:
            media.mkdir(exist_ok=True)
            media.chmod(0o755)
        for file in package.files:
            with replacing(media / file.name) as temporary:
                shutil.copyfile(file.source, temporary)
                temporary.chmod(0o644)
        with replacing(article) as temporary:
            temporary.write_text(package.markdown, encoding="utf-8")
            temporary.chmod(0o644)
        # Only now nothing refers to the files of the previous version.
        if not package.files:
            _remove_folder(media)
            return
        names = {file.name for file in package.files}
        for path in media.iterdir():
            if path.name not in names:
                path.unlink()

    def _remove(self, slug: str) -> None:
        article, handwritten, media = self._paths(slug)
        article.unlink(missing_ok=True)
        if not handwritten.exists():
            _remove_folder(media)


def _remove_folder(folder: Path) -> None:
    try:
        shutil.rmtree(folder)
    except FileNotFoundError:
        pass


def make_publisher(settings: Settings) -> Publisher | None:
    if settings.site_articles_dir and settings.site_media_dir:
        return LocalSite(settings.site_articles_dir, settings.site_media_dir)
    return None


def page_url(settings: Settings, slug: str) -> str:
    return f"{settings.site_url}/statti/{slug}/"


async def publish_draft(
    sessions: Sessions, publisher: Publisher | None, settings: Settings, draft_id: int
) -> None:
    """Does nothing unless the draft waits for publishing. After a crash it can be called again."""
    try:
        await _publish(sessions, publisher, settings, draft_id)
    except PublishError as error:
        await _mark_failed(sessions, draft_id, str(error))
    except Exception:
        logger.exception("Draft %s was not published", draft_id)
        await _mark_failed(sessions, draft_id, "Сталася несподівана помилка. Спробуйте опублікувати ще раз.")


async def _publish(
    sessions: Sessions, publisher: Publisher | None, settings: Settings, draft_id: int
) -> None:
    # Every session below is short: files and the page take long and must not hold a transaction.
    async with sessions() as session:
        draft = await session.get(Draft, draft_id)
    if draft is None or draft.status is not Status.PUBLISHING:
        return
    if publisher is None:
        raise PublishError(NOT_CONFIGURED)
    article = assemble(draft, settings.media_dir).article
    if article.problems:
        raise PublishError("\n".join(article.problems))

    today = datetime.now(settings.tz).date()
    slug = draft.slug
    if slug is None:
        slug = await _free_slug(sessions, publisher, slugify(article.title) or f"stattia-{draft.id}")
    async with sessions() as session:
        draft = await service.get(session, draft_id, lock=True)
        if draft.status is not Status.PUBLISHING:
            return
        # Saved before any file is written, so that a restart continues with the same address.
        draft.slug = slug
        draft.published_on = draft.published_on or today
        await session.commit()

    ready = assemble(draft, settings.media_dir)
    markdown = render_file(
        ready.article,
        byline=ready.byline,
        category=draft.category,
        published=draft.published_on,
        modified=today,
    )
    await publisher.publish(Package(draft.slug, markdown, ready.files))
    if settings.site_check_url:
        await _wait_for_page(f"{settings.site_check_url}/statti/{draft.slug}/", ready.article.title)

    async with sessions() as session:
        draft = await service.get(session, draft_id, lock=True)
        if draft.status is Status.PUBLISHING:
            await service.mark_published(session, draft)
            await session.commit()


async def _mark_failed(sessions: Sessions, draft_id: int, reason: str) -> None:
    async with sessions() as session:
        draft = await service.get(session, draft_id, lock=True)
        if draft.status is Status.PUBLISHING:
            await service.mark_failed(session, draft, reason)
            await session.commit()


async def _free_slug(sessions: Sessions, publisher: Publisher, wanted: str) -> str:
    wanted = wanted[:MAX_SLUG].rstrip("-")
    for number in count(1):
        slug = wanted if number == 1 else f"{wanted}-{number}"
        async with sessions() as session:
            reserved = await session.scalar(select(Draft.id).where(Draft.slug == slug))
        if reserved is None and not await publisher.taken(slug):
            return slug


async def _wait_for_page(url: str, title: str) -> None:
    title = " ".join(title.split())
    problem = "сайт не відповідає"
    try:
        async with asyncio.timeout(PAGE_DEADLINE), httpx.AsyncClient(timeout=PAGE_TIMEOUT) as client:
            while True:
                try:
                    response = await client.get(url)
                except httpx.RequestError as error:
                    logger.info("%s is not ready: %r", url, error)
                else:
                    if response.status_code != 200:
                        problem = f"сайт відповідає з кодом {response.status_code}"
                    elif title in " ".join(html.unescape(response.text).split()):
                        return
                    else:
                        problem = "на сторінці немає заголовка статті"
                await asyncio.sleep(PAGE_INTERVAL)
    except TimeoutError:
        raise PublishError(
            f"Файли статті вже на сайті, але сторінка не відкрилася: {problem}. "
            "Спробуйте опублікувати ще раз."
        ) from None


async def withdraw_draft(
    sessions: Sessions, publisher: Publisher | None, draft_id: int, actor_id: int
) -> None:
    """Takes the page off the site and turns the article back into a draft."""
    async with sessions() as session:
        draft = await service.get(session, draft_id, lock=True)
        actor = await session.get(User, actor_id)
        if actor is None:
            raise DraftError("Такого користувача немає.")
        await service.reopen(session, draft, actor)
        # Without an address nothing has ever been written.
        if draft.slug:
            if publisher is None:
                raise DraftError(NOT_CONFIGURED)
            try:
                await publisher.remove(draft.slug)
            except Exception as error:
                logger.exception("Draft %s was not taken off the site", draft_id)
                raise DraftError("Не вдалося прибрати статтю з сайту. Спробуйте ще раз.") from error
        await session.commit()
