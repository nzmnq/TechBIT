"""Turns a draft from the database into an article and the list of files it needs."""

import re
import unicodedata
from dataclasses import dataclass, field, replace
from pathlib import Path
from urllib.parse import unquote

from app.articles import media
from app.articles.compose import PictureRef, compose, cut_at_pictures
from app.articles.models import Block, BlockKind, Draft, MediaState, Status
from app.articles.types import Article, BlockView, Byline, SiteFile

MEDIA_URL = "/media/articles"
TEAM_BYLINE = Byline(name="Команда TechBIT", role="Розробники WheelGuard")


@dataclass(frozen=True, slots=True)
class Movable:
    """A photo that takes another place in the article when it takes another place in the draft."""

    block_id: int
    source: Path
    caption: str


@dataclass(frozen=True, slots=True)
class Assembled:
    article: Article
    byline: Byline
    files: tuple[SiteFile, ...]
    # In the order of the article.
    movable: tuple[Movable, ...] = ()
    # Numbers of the blocks: ordinary photos for which files with names have left no place.
    spare: tuple[int, ...] = ()
    # Those that have failed, but another one stands in their place now.
    replaced: tuple[int, ...] = ()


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
    # Only the order was left to go by, so some photos may stand in the wrong places.
    by_order: bool = False
    # Ordinary photos without a place where files with names have one: they may be the same pictures.
    spare: list[Block] = field(default_factory=list)
    replaced: list[Block] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)

    def holds(self, block: Block) -> bool:
        return any(block is other for other in self.found.values())

    def movable(self, blocks: list[Block]) -> list[Block]:
        """Photos that stand by their order. One that was found by its name does not move."""
        photos = [block for block in blocks if block.kind is BlockKind.PHOTO]
        nameless = [block for block in photos if not block.file_name]
        # Ordinary photos take places by their order, so they change places only with each other.
        taken = [block for block in self.found.values() if block.kind is BlockKind.PHOTO]
        by_order = any(not block.file_name or block.media_state is MediaState.FAILED for block in taken)
        if by_order and len(nameless) > 1:
            return nameless
        # Another photo with the same name could take the place too.
        names = {_file_name(block.file_name) for block in taken if block.file_name}
        free = [block for block in photos if not self.holds(block)]
        return [b for b in free if (_file_name(b.file_name) not in names if b.file_name else not by_order)]


def _names(paths: list[str]) -> str:
    return ", ".join(dict.fromkeys(re.split(r"[/\\]", unquote(path))[-1] for path in paths))


def _kind_of(ref: PictureRef) -> BlockKind:
    return media.kind_of(_file_name(ref.path), None) or BlockKind.PHOTO


def _for_places(blocks: list[Block], order: dict[Block, int], text: int) -> list[Block]:
    """Ordinary photos in the order in which they fill the text. One before the text is a cover."""
    photos = [block for block in blocks if block.kind is BlockKind.PHOTO and not block.file_name]
    before = [block for block in photos if order[block] < text]
    after = [block for block in photos if order[block] > text]
    return after if len(before) == 1 else after + before


def _sent_again(
    refs: list[tuple[int, PictureRef]], found: dict[int, Block], blocks: list[Block], order: dict[Block, int]
) -> list[Block]:
    """Ordinary photos that stood where files with names stand now.

    If there was a photo for every place before the first file came, the files are the same pictures
    once more, and the other photos stay where they were.
    """
    pictures = [ref for _, ref in refs if _kind_of(ref) is BlockKind.PHOTO]
    first = min((order[found[id(ref)]] for ref in pictures if id(ref) in found), default=0)
    photos = _for_places(blocks[:first], order, refs[0][0])
    came = sorted((ref for ref in pictures if id(ref) in found), key=lambda ref: order[found[id(ref)]])
    # The ordinary photos of the first files were removed already or never sent.
    gone = {id(ref) for ref in came[: max(len(pictures) - len(photos), 0)]}
    pictures = [ref for ref in pictures if id(ref) not in gone]
    if len(photos) < len(pictures):
        return []
    return [photo for ref, photo in zip(pictures, photos, strict=False) if id(ref) in found]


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
    missing: list[str] = []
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
    order = {block: number for number, block in enumerate(blocks)}
    again: list[Block] = []
    if empty:
        again = _sent_again(refs, places.found, blocks, order)
        queue = [b for b in blocks if b.kind is not BlockKind.TEXT and not b.file_name and b not in again]
        queue.sort(key=lambda block: order[block] < empty[0][0])
        for _, ref in empty:
            if block := next((b for b in queue if b.kind is _kind_of(ref)), None):
                queue.remove(block)
                places.found[id(ref)] = block
            else:
                missing.append(ref.path)
        if missing:
            places.warnings.append(
                f"Бракує файлів, згаданих у тексті: {_names(missing)}. "
                "Якщо їх не надіслати, стаття вийде без них."
            )

    good = (MediaState.PENDING, MediaState.READY)
    free = [block for block in blocks if block.media_state in good and not places.holds(block)]
    for lost in blocks:
        if lost.media_state is not MediaState.FAILED or not places.holds(lost):
            continue
        # The same photo sent once more, as the card asks: with the same name, otherwise without any.
        later = [b for b in free if b.kind is lost.kind and order[b] > order[lost] and b not in again]
        same = [b for b in later if _file_name(b.file_name or "") == _file_name(lost.file_name or "")]
        if block := next(iter(same or [b for b in later if not b.file_name]), None):
            free.remove(block)
            places.found = {ref: block if b is lost else b for ref, b in places.found.items()}
            places.replaced.append(lost)

    if any(block.kind is BlockKind.PHOTO and block.file_name for block in places.found.values()):
        fill = _for_places(blocks, order, refs[0][0])
        places.spare = [block for block in free if block in fill]
    guesses = sum(not block.file_name for block in places.found.values())
    unplaced = any(block.kind is BlockKind.PHOTO and not block.file_name for block in free)
    names = any(block.file_name for block in places.found.values())
    places.by_order = guesses > 1 or bool(guesses and (missing or places.replaced or names and unplaced))
    if inside:
        places.warnings.append(
            f"Не можу поставити на місце: {_names(inside)}. Фото має стояти в тексті окремим рядком, "
            "а не в реченні, списку, цитаті чи таблиці."
        )
    return places


def _by_order(is_written: bool, can_swap: bool) -> str:
    """Why photos may stand in the wrong places and what helps while the author is still writing."""
    text = (
        "Telegram прибирає назви звичайних фото, тому вони стали на місця за порядком. "
        "Перевірте, чи кожне на своєму."
    )
    if can_swap:
        text += " Якщо ні, натисніть «Ще», а тоді «Поміняти фото місцями»."
    if is_written:
        text += " Фото, надіслані файлами, зберігають назви й самі стають на свої місця."
    return text


def _without_place(spare: list[Block], blocks: list[Block], can_remove: bool) -> str:
    texts = [number for number, block in enumerate(blocks) if block.kind is BlockKind.TEXT]
    where = "окремо"
    if blocks.index(spare[0]) > texts[-1]:
        where = "у кінці статті"
    elif blocks.index(spare[-1]) < texts[0]:
        where = "на початку статті"
    if len(spare) == 1:
        text = f"1 фото без назви стоїть {where}: у тексті для нього немає місця."
        extra = "Якщо воно зайве"
    else:
        text = f"{len(spare)} фото без назв стоять {where}: у тексті для них немає місця."
        extra = "Якщо вони зайві"
    return f"{text} {extra}, натисніть «Ще», а тоді «Прибрати фото без назв»." if can_remove else text


def assemble(draft: Draft, media_dir: Path, slug: str | None = None) -> Assembled:
    """Without a slug the result is good for a preview: texts are final, addresses are not."""
    base = f"{MEDIA_URL}/{slug or draft.slug or 'draft'}"
    places = _find_places(draft.blocks)
    can_move, movable = places.movable(draft.blocks), []
    views: list[BlockView] = []
    files: dict[str, SiteFile] = {}

    def show(block: Block, caption: str, album: str | None) -> None:
        if block.media_state is not MediaState.READY:
            return
        main, poster = _media_files(block, media_dir)
        files.update({file.name: file for file in (main, poster) if file})
        if block in can_move:
            can_move.remove(block)  # a picture named twice in the text stands in two places
            movable.append(Movable(block.id, main.source, caption))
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
    warnings = [*places.warnings, *article.warnings]
    is_written = draft.status is Status.COLLECTING
    has_menu = is_written and not draft.asks_draft_id  # the card only asks until the author has answered
    if places.spare:
        warnings.insert(0, _without_place(places.spare, draft.blocks, has_menu))
    if places.by_order:
        warnings.insert(0, _by_order(is_written, has_menu and len(movable) > 1))
    article = replace(article, warnings=warnings)
    spare, replaced = (tuple(block.id for block in found) for found in (places.spare, places.replaced))
    return Assembled(article, byline, tuple(files.values()), tuple(movable), spare, replaced)
