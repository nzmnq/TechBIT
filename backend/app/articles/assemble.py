"""Turns a draft from the database into an article and the list of files it needs."""

from dataclasses import dataclass
from pathlib import Path

from app.articles.compose import compose
from app.articles.models import Block, BlockKind, Draft, MediaState
from app.articles.types import Article, BlockView, Byline, SiteFile

MEDIA_URL = "/media/articles"
TEAM_BYLINE = Byline(name="Команда TechBIT", role="Розробники WheelGuard")


@dataclass(frozen=True, slots=True)
class Assembled:
    article: Article
    byline: Byline
    files: tuple[SiteFile, ...]


def byline_of(draft: Draft) -> Byline:
    if draft.byline or draft.webhook:
        return Byline(name=draft.byline or draft.webhook.name, role="Автоматичний допис")
    if draft.author and draft.author.site_author:
        return Byline(name=draft.author.name, role="", author_id=draft.author.site_author)
    return TEAM_BYLINE


def _media_files(block: Block, media_dir: Path) -> tuple[SiteFile, SiteFile | None]:
    # The block id in the name: a replaced photo gets a new address and is not hidden by a cache.
    file = Path(block.file_path)
    main = SiteFile(f"{block.kind}-{block.id}{file.suffix}", media_dir / file)
    if not block.poster_path:
        return main, None
    poster = Path(block.poster_path)
    return main, SiteFile(f"{block.kind}-{block.id}-poster{poster.suffix}", media_dir / poster)


def assemble(draft: Draft, media_dir: Path, slug: str | None = None) -> Assembled:
    """Without a slug the result is good for a preview: texts are final, addresses are not."""
    base = f"{MEDIA_URL}/{slug or draft.slug or 'draft'}"
    views: list[BlockView] = []
    files: list[SiteFile] = []
    for block in draft.blocks:
        if block.kind is BlockKind.TEXT:
            views.append(BlockView(BlockKind.TEXT, text=block.text, continues=block.continues))
        elif block.media_state is MediaState.READY:
            main, poster = _media_files(block, media_dir)
            files += [main, poster] if poster else [main]
            views.append(
                BlockView(
                    block.kind,
                    text=block.text,
                    album=block.album,
                    url=f"{base}/{main.name}",
                    poster_url=f"{base}/{poster.name}" if poster else None,
                    width=block.width,
                    height=block.height,
                )
            )
    byline = byline_of(draft)
    article = compose(views, title=draft.title, byline=byline, category=draft.category)
    return Assembled(article, byline, tuple(files))
