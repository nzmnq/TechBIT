"""Turns a draft from the database into an article and the list of files it needs."""

import re
import unicodedata
from dataclasses import dataclass, field, replace
from pathlib import Path
from urllib.parse import unquote

from app.articles import media
from app.articles.compose import PictureRef, compose, cut_at_pictures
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


def _file_name(path: str) -> str:
    """The last part of a path in a form that can be compared. NFC: macOS may split "й" and "ї" in two."""
    name = re.split(r"[/\\]", unquote(path))[-1]
    return unicodedata.normalize("NFC", name).replace(" ", "_").casefold()


@dataclass(slots=True)
class _Places:
    """Which photos and videos stand where a Markdown file names them."""

    # By the number of the text block in the draft: its text cut at the pictures.
    cuts: dict[int, list[str | list[PictureRef]]] = field(default_factory=dict)
    # By id() of the PictureRef: the same picture may be named twice.
    found: dict[int, Block] = field(default_factory=dict)
    warnings: list[str] = field(default_factory=list)

    def holds(self, block: Block) -> bool:
        return any(block is other for other in self.found.values())


def _names(paths: list[str]) -> str:
    return ", ".join(dict.fromkeys(re.split(r"[/\\]", unquote(path))[-1] for path in paths))


def _find_places(blocks: list[Block]) -> _Places:
    """Only for texts from Telegram: a webhook names its files with attachment://."""
    places = _Places()
    refs: list[tuple[int, PictureRef]] = []
    inside: list[str] = []
    for number, block in enumerate(blocks):
        if block.kind is not BlockKind.TEXT or block.telegram_chat_id is None or "![" not in block.text:
            continue
        parts, stuck = cut_at_pictures(block.text)
        inside += stuck
        if own := [(number, ref) for part in parts if not isinstance(part, str) for ref in part]:
            places.cuts[number] = parts
            refs += own

    # A file sent as a file keeps its name.
    named = [block for block in blocks if block.kind is not BlockKind.TEXT and block.file_name]
    by_path: dict[str, Block] = {}
    empty: list[tuple[int, PictureRef]] = []
    for number, ref in refs:
        same = (b for b in named if _file_name(b.file_name) == _file_name(ref.path))
        if block := next(same, None):
            named.remove(block)
            by_path[ref.path] = block
        elif not (block := by_path.get(ref.path)):
            empty.append((number, ref))
            continue
        places.found[id(ref)] = block

    # Telegram takes the name away from an ordinary photo, so only the order is left. A photo sent
    # before the text may be a cover: those after it go first.
    if empty:
        first = empty[0][0]
        order = [*range(first, len(blocks)), *range(first)]
        nameless = [
            blocks[n] for n in order if blocks[n].kind is not BlockKind.TEXT and not blocks[n].file_name
        ]
        missing = []
        for _, ref in empty:
            kind = media.kind_of(_file_name(ref.path), None) or BlockKind.PHOTO
            if block := next((b for b in nameless if b.kind is kind), None):
                nameless.remove(block)
                places.found[id(ref)] = block
            else:
                missing.append(ref.path)
        if len(empty) > 1 and len(missing) < len(empty):
            places.warnings.append(
                "Фото прийшли без назв файлів, тому стали на місця з тексту за порядком. "
                "Перегляньте, чи кожне на своєму."
            )
        if missing:
            places.warnings.append(
                f"Бракує файлів, згаданих у тексті: {_names(missing)}. "
                "Якщо їх не надіслати, стаття вийде без них."
            )
    if inside:
        places.warnings.append(
            f"Не можу поставити на місце: {_names(inside)}. Фото має стояти в тексті окремим рядком, "
            "а не в реченні, списку, цитаті чи таблиці."
        )
    return places


def assemble(draft: Draft, media_dir: Path, slug: str | None = None) -> Assembled:
    """Without a slug the result is good for a preview: texts are final, addresses are not."""
    base = f"{MEDIA_URL}/{slug or draft.slug or 'draft'}"
    places = _find_places(draft.blocks)
    views: list[BlockView] = []
    files: dict[str, SiteFile] = {}

    def show(block: Block, caption: str, album: str | None) -> None:
        if block.media_state is not MediaState.READY:
            return
        main, poster = _media_files(block, media_dir)
        files.update({file.name: file for file in (main, poster) if file})
        views.append(
            BlockView(
                block.kind,
                text=caption,
                album=album,
                url=f"{base}/{main.name}",
                poster_url=f"{base}/{poster.name}" if poster else None,
                width=block.width,
                height=block.height,
            )
        )

    for number, block in enumerate(draft.blocks):
        if block.kind is not BlockKind.TEXT:
            if not places.holds(block):
                show(block, block.text, block.album)
            continue
        for index, part in enumerate(places.cuts.get(number, [block.text])):
            if isinstance(part, str):
                views.append(BlockView(BlockKind.TEXT, text=part, continues=block.continues and index == 0))
                continue
            album = f"md-{number}-{index}" if len(part) > 1 else None
            for ref in part:
                if placed := places.found.get(id(ref)):
                    show(placed, ref.label or placed.text, album)
    byline = byline_of(draft)
    article = compose(views, title=draft.title, byline=byline, category=draft.category)
    article = replace(article, warnings=[*places.warnings, *article.warnings])
    return Assembled(article, byline, tuple(files.values()))
