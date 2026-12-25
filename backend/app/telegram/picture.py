"""The top of an article page as a picture, for the person who decides whether to publish it."""

import asyncio
import hashlib
import io
import logging
import math
import re
from functools import cache
from pathlib import Path

from aiogram.types import BufferedInputFile
from PIL import Image, ImageDraw, ImageFont, ImageOps

from app.articles.assemble import Assembled
from app.articles.types import BlockKind

logger = logging.getLogger(__name__)

# Change it together with the drawing: pictures that are already in chats are then drawn again.
VERSION = 1
FONTS = Path(__file__).parent / "fonts"
WIDTH, MARGIN = 1080, 56
PHOTO_HEIGHTS = (420, 720)
CELL, GAP = 320, 16
# The colours of the site, see website/DESIGN.md.
PAPER, INK, SECONDARY, HAIRLINE, ORANGE = "#ffffff", "#121212", "#3d3d3a", "#c9c9c2", "#c2410c"

# Each font file holds only its own letters. Anything else, such as emoji, is left out of the picture.
CYRILLIC = "\u0301\u0400-\u045f\u0490\u0491\u04b0\u04b1\u2116"
LATIN = "\u0020-\u007e\u00a0-\u00ff\u2010-\u2027\u2030-\u203a\u20ac\u2122\u2212"
RUN = re.compile(f"[{CYRILLIC}]+|[{LATIN}]+")
FOREIGN = re.compile(f"[^{CYRILLIC}{LATIN}]+")
IS_CYRILLIC = re.compile(f"[{CYRILLIC}]")


@cache
def _font(script: str, size: int, weight: int, width: int) -> ImageFont.FreeTypeFont:
    font = ImageFont.truetype(FONTS / f"roboto-flex-{script}.woff2", size)
    wanted = {b"Weight": weight, b"Width": width}
    axes = font.get_variation_axes()
    font.set_variation_by_axes([wanted.get(axis["name"], axis["default"]) for axis in axes])
    return font


class _Style:
    def __init__(self, size: int, line: int, weight: int, width: int = 100):
        self.line = line
        self._look = (size, weight, width)

    def runs(self, text: str) -> list[tuple[str, ImageFont.FreeTypeFont]]:
        scripts = ((run, "cyrillic" if IS_CYRILLIC.match(run) else "latin") for run in RUN.findall(text))
        return [(run, _font(script, *self._look)) for run, script in scripts]

    def length(self, text: str) -> float:
        return sum(font.getlength(run) for run, font in self.runs(text))

    def wrap(self, text: str, room: int, limit: int) -> list[str]:
        """Lines that fit into the room. What is over the limit is replaced with an ellipsis."""
        lines = [""]
        for word in FOREIGN.sub(" ", text).split():
            longer = f"{lines[-1]} {word}".lstrip()
            if lines[-1] and self.length(longer) > room:
                lines.append(word)
            else:
                lines[-1] = longer
        if len(lines) > limit:
            last = lines[limit - 1].rstrip(" ,;:.")
            lines = [*lines[: limit - 1], f"{last}…"]
        return [line for line in lines if line]


WORDMARK = _Style(36, 40, 800)
TITLE = _Style(74, 78, 800, 84)
LEAD = _Style(36, 52, 400)


def _first_picture(assembled: Assembled) -> Path | None:
    sources = {file.name: file.source for file in assembled.files}
    for part in assembled.article.parts:
        for block in part if isinstance(part, list) else ():
            url = block.url if block.kind is BlockKind.PHOTO else block.poster_url
            if url:
                return sources[url.rsplit("/", 1)[-1]]
    return None


def _photo(path: Path) -> Image.Image:
    with Image.open(path) as image:
        height = round(WIDTH * image.height / image.width)
        lowest, highest = PHOTO_HEIGHTS
        return ImageOps.fit(image.convert("RGB"), (WIDTH, min(max(height, lowest), highest)))


def draw(assembled: Assembled) -> bytes:
    article, room = assembled.article, WIDTH - 2 * MARGIN
    title = TITLE.wrap(article.title, room, 5)
    lead = LEAD.wrap(article.lead, room, 4)
    source = _first_picture(assembled)
    photo = _photo(source) if source else None

    top = 104
    height = top + 48 + len(title) * TITLE.line + (24 + len(lead) * LEAD.line if lead else 0) + 48
    page = Image.new("RGB", (WIDTH, height + (photo.height if photo else 0)), PAPER)
    canvas = ImageDraw.Draw(page)

    def write(text: str, style: _Style, x: float, y: int, color: str) -> float:
        # On one baseline: the two font files have different letters and so different heights.
        for run, font in style.runs(text):
            canvas.text((x, y + style.line * 0.78), run, color, font, anchor="ls")
            x += font.getlength(run)
        return x

    x = MARGIN
    for part, color in (("whe", INK), ("e", ORANGE), ("lguard", INK)):
        x = write(part, WORDMARK, x, 32, color)
    canvas.line((0, top, WIDTH, top), HAIRLINE, 2)
    y = top + 48
    for line in title:
        write(line, TITLE, MARGIN, y, INK)
        y += TITLE.line
    y += 24
    for line in lead:
        write(line, LEAD, MARGIN, y, SECONDARY)
        y += LEAD.line
    if photo:
        page.paste(photo, (0, height))
    result = io.BytesIO()
    page.save(result, "JPEG", quality=88)
    return result.getvalue()


def draw_numbered(photos: list[Path]) -> bytes:
    """Small photos with numbers, to choose the two that change places."""
    columns = math.ceil(math.sqrt(len(photos)))
    rows, step = math.ceil(len(photos) / columns), CELL + GAP
    sheet = Image.new("RGB", (columns * step + GAP, rows * step + GAP), PAPER)
    canvas, font = ImageDraw.Draw(sheet), _font("latin", 48, 800, 100)
    for index, path in enumerate(photos):
        x, y, number = GAP + index % columns * step, GAP + index // columns * step, str(index + 1)
        with Image.open(path) as image:
            sheet.paste(ImageOps.pad(image.convert("RGB"), (CELL, CELL), color=HAIRLINE), (x, y))
        width = font.getlength(number) + 40
        canvas.rectangle((x, y, x + width, y + 68), INK)
        canvas.text((x + width / 2, y + 34), number, PAPER, font, anchor="mm")
    result = io.BytesIO()
    sheet.save(result, "JPEG", quality=88)
    return result.getvalue()


class Page:
    """The picture of one draft. It is drawn when the first chat needs it."""

    def __init__(self, assembled: Assembled):
        article, source = assembled.article, _first_picture(assembled)
        # The name of a file stays when the photo in it is replaced, the time does not.
        photo = f"{source.name} {source.stat().st_mtime_ns}" if source and source.exists() else ""
        look = "\n".join((str(VERSION), article.title, article.lead, photo))
        self.key = hashlib.sha256(look.encode()).hexdigest()[:32]
        self._assembled = assembled
        self._jpeg: bytes | None = None
        self._failed = False

    async def file(self) -> BufferedInputFile | None:
        """None when it could not be drawn: the card is then shown as text."""
        if self._jpeg is None and not self._failed:
            try:
                self._jpeg = await asyncio.to_thread(draw, self._assembled)
            except Exception:
                logger.exception("The page was not drawn")
                self._failed = True
        return BufferedInputFile(self._jpeg, "page.jpg") if self._jpeg else None
