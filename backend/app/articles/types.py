"""Plain data passed between the parts of the article pipeline."""

from dataclasses import dataclass, field
from enum import StrEnum
from pathlib import Path


class BlockKind(StrEnum):
    TEXT = "text"
    PHOTO = "photo"
    VIDEO = "video"


@dataclass(frozen=True, slots=True)
class BlockView:
    kind: BlockKind
    text: str = ""  # Markdown for text, plain caption for media
    continues: bool = False
    album: str | None = None
    # Media only: public addresses on the site and the size in pixels.
    url: str | None = None
    poster_url: str | None = None
    width: int | None = None
    height: int | None = None


@dataclass(frozen=True, slots=True)
class Byline:
    name: str
    role: str
    # Set when the author is one of TEAM_MEMBERS on the site.
    author_id: str | None = None


@dataclass(frozen=True, slots=True)
class MediaInfo:
    width: int
    height: int
    poster: str | None = None


@dataclass(frozen=True, slots=True)
class Article:
    title: str
    lead: str
    description: str
    body: str
    words: int
    reading_minutes: int
    photos: int
    videos: int
    media: dict[str, MediaInfo] = field(default_factory=dict)
    # The same body in parts: Markdown text, or photos and videos that stand together.
    parts: list[str | list[BlockView]] = field(default_factory=list)
    # Reasons the article cannot be published, and things worth fixing. Shown to people as is.
    problems: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)


@dataclass(frozen=True, slots=True)
class SiteFile:
    name: str
    source: Path


@dataclass(frozen=True, slots=True)
class Package:
    """Everything the site needs for one article."""

    slug: str
    markdown: str
    files: tuple[SiteFile, ...] = ()
