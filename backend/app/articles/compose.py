"""Turns the blocks of a draft into one article and writes the file for the site.

The first half reads Markdown line by line: that is enough to find the title and the lead and to
clean the body. The site renders the result with a full parser.
"""

import json
import re
import string
from collections.abc import Collection, Iterator
from dataclasses import dataclass
from datetime import date
from enum import Enum, auto
from math import ceil

from app.articles.models import BlockKind
from app.articles.rules import forbidden
from app.articles.types import Article, BlockView, Byline, MediaInfo

MAX_TITLE = 120  # a longer first line is a paragraph
SHORT_TITLE = 90
MAX_LEAD = 500
CUT_LEAD = 400
MIN_DESCRIPTION = 40
MAX_DESCRIPTION = 160
MAX_CUT = 10_000  # a longer paragraph is not worth the search for a clean cut
MAX_DEPTH = 6  # quotes and lists inside each other
MAX_FRAGMENTS = 10
WORDS_PER_MINUTE = 180
ABOUT = "Матеріал команди TechBIT, яка розробляє систему WheelGuard."


# --- Markdown -------------------------------------------------------------------------------------


class Kind(Enum):
    BLANK = auto()
    TEXT = auto()
    HEADING = auto()
    LIST = auto()
    QUOTE = auto()
    TABLE = auto()
    CODE = auto()
    RULE = auto()


@dataclass(slots=True)
class Piece:
    kind: Kind
    text: str


@dataclass(frozen=True, slots=True)
class PictureRef:
    """A place for a picture: ![label](path)."""

    path: str
    label: str


# The text may come from anyone who knows a webhook address, so no pattern may be slow on hostile
# input: possessive quantifiers ("++", "*+") and "not the next mark" conditions keep them linear.
_FENCE = re.compile(r" {0,3}(?P<mark>`{3,}+(?=[^`]*$)|~{3,}+)")
_HEADING = re.compile(r" {0,3}#{1,6}(?:\s|$)")
_RULE = re.compile(r" {0,3}([-*_])(?:\s*+\1){2,}+\s*+$")
_QUOTE = re.compile(r" {0,3}> ?")
_ITEM = re.compile(r"\s*+(?:(?:[-*+]|\d{1,9}[.)])\s++|[•●▪◦]\s*+)(?=\S)")
_TABLE_LINE = re.compile(r"\s*+\|?\s*+:?-++:?\s*+(?:\|\s*+:?-++:?\s*+)*+\|?\s*+$")
_UNDERLINE = re.compile(r" {0,3}(?:=+|-+)\s*")
_NESTED = r"(?:[^\S\n]*+(?:>|(?:[-*+]|\d{1,9}[.)])[^\S\n]))"
_TOO_DEEP = re.compile(rf"^({_NESTED}{{{MAX_DEPTH}}}){_NESTED}++")

CODE_SPAN = r"(?<!`)(?P<ticks>`++)(?P<code>.{1,1000}?)(?<!`)(?P=ticks)(?!`)"
_LABEL = r"\[(?P<label>(?:\\.|[^\\\[\]])*+)\]"
_TARGET = (
    r"\(\s*+(?P<url><[^<>\n]*+>|(?:[^\s()<>]|\([^\s()]*+\))*+)"
    r"(?:\s++(?:\"(?:\\.|[^\"\\])*+\"|'(?:\\.|[^'\\])*+'))?\s*+\)"
)
_ESCAPED = re.compile(rf"\\(?P<char>[{re.escape(string.punctuation)}])|{CODE_SPAN}")
_LINK = re.compile(rf"!?{_LABEL}{_TARGET}")
_IMAGE = re.compile(rf"(?P<skip>\\.|{CODE_SPAN})|(?P<bangs>!++)(?:{_LABEL}{_TARGET}|(?P<open>(?=\[)))?")
_PICTURE = re.compile(rf"\s*+!{_LABEL}{_TARGET}")
_TOP_HEADING = re.compile(rf"^({_NESTED}*+ {{0,3}})#(?=\s|$)", re.MULTILINE)
_LINE_MARKS = re.compile(r"^[^\S\n]*+(?:(?:>|(?:[-*+]|#{1,6})[^\S\n])[^\S\n]*+)++", re.MULTILINE)
_HEADING_END = re.compile(r"^([^\S\n]*+#{1,6}[^\S\n].*?)[^\S\n]#++[^\S\n]*+$", re.MULTILINE)
_BOLD = re.compile(r"\*\*(?=\S)((?:(?!\*\*(?!\*)).)++)(?<=\S)\*\*(?!\*)")
_EMPHASIS = (
    (re.compile(r"\*\*(?=\S)((?:(?!\*\*).)++)(?<=\S)\*\*", re.DOTALL), r"\1"),
    (re.compile(r"\*(?=\S)([^*]++)(?<=\S)\*"), r"\1"),
    (re.compile(r"(?<!\w)(__?)(?=\S)((?:(?!(?<!\w)\1(?=\S)).)+?)(?<=\S)\1(?!\w)", re.DOTALL), r"\2"),
    (re.compile(r"~~(?=\S)((?:(?!~~).)++)(?<=\S)~~", re.DOTALL), r"\1"),
)
# Characters that are text and not marks are moved out of the way while the marks are removed.
_HIDE = {ord(char): 0xF0000 + ord(char) for char in string.punctuation}
_SHOW = {hidden: char for char, hidden in _HIDE.items()}


def _closes(mark: str, line: str) -> bool:
    return len(line) >= len(mark) and not line.strip(mark[0])


def split(markdown: str) -> Iterator[tuple[Kind, list[str]]]:
    """The smallest parts in order: a code block, a quote, a table, a list item or a single line."""
    lines = markdown.splitlines()
    start = 0
    while start < len(lines):
        line = lines[start]
        end = start + 1
        if not line.strip():
            kind = Kind.BLANK
        elif fence := _FENCE.match(line):
            kind = Kind.CODE
            while end < len(lines) and not _closes(fence["mark"], lines[end].strip()):
                end += 1
            if end == len(lines):
                lines.append(fence[0])  # an open block would swallow the rest of the article
            end += 1
        elif _HEADING.match(line):
            kind = Kind.HEADING
        elif _RULE.match(line):
            kind = Kind.RULE
        elif _QUOTE.match(line):
            kind = Kind.QUOTE
            while end < len(lines) and _QUOTE.match(lines[end]):
                end += 1
        elif line.lstrip().startswith("|") or (
            "|" in line and end < len(lines) and "|" in lines[end] and _TABLE_LINE.match(lines[end])
        ):
            kind = Kind.TABLE
            while end < len(lines) and "|" in lines[end]:
                end += 1
        elif _ITEM.match(line):
            kind = Kind.LIST
            while end < len(lines) and re.match(r"(?:\t| {2,})\S", lines[end]):
                if _ITEM.match(lines[end]) or _FENCE.match(lines[end]):
                    break
                end += 1
        else:
            kind = Kind.TEXT
        part = lines[start:end]
        if kind in (Kind.QUOTE, Kind.LIST):
            part = [_TOO_DEEP.sub(r"\1", line) for line in part]
        yield kind, part
        start = end


def parse(markdown: str) -> list[Piece]:
    """Paragraphs, headings, lists and so on, as they look on the page."""
    found: list[tuple[Kind, list[str]]] = []
    joined = False
    for kind, lines in split(markdown):
        if kind is Kind.BLANK:
            joined = False
            continue
        last = found[-1][0] if joined else None
        if last is Kind.TEXT and _UNDERLINE.fullmatch(lines[0]):
            found[-1] = Kind.HEADING, ["## " + " ".join(" ".join(found[-1][1]).split())]
        elif (kind is Kind.LIST and last is Kind.LIST) or (
            kind is Kind.TEXT and last in (Kind.TEXT, Kind.LIST, Kind.QUOTE)
        ):
            found[-1][1].extend(lines)
        else:
            found.append((kind, lines))
        joined = True
    return [Piece(kind, "\n".join(lines)) for kind, lines in found]


def quoted(markdown: str) -> str:
    return "\n".join(f"> {line}".rstrip() for line in markdown.splitlines())


def unquoted(markdown: str) -> str:
    return "\n".join(_QUOTE.sub("", line, count=1) for line in markdown.splitlines())


def plain_text(markdown: str) -> str:
    """The text without Markdown marks, in one line."""
    text = _ESCAPED.sub(lambda m: (m["char"] or m["code"]).translate(_HIDE), markdown)
    for _ in range(2):  # the second time for a picture inside a link
        text = _LINK.sub(lambda m: m["label"], text)
    text = re.sub(r"<(https?://[^\s<>]+)>", r"\1", text)
    text = _LINE_MARKS.sub("", _HEADING_END.sub(r"\1", text))
    for pattern, replacement in _EMPHASIS:
        text = pattern.sub(replacement, text)
    return " ".join(text.translate(_SHOW).split())


def subheading(line: str) -> str | None:
    """A short line that is bold from start to end is how people write headings in Telegram."""
    if "\n" in line or _BOLD.sub("", line).strip():
        return None
    plain = plain_text(line)
    if not re.search(r"\w", plain) or len(plain) > MAX_TITLE or plain[-1] in ".!;,":
        return None
    return "## " + _BOLD.sub(r"\1", line.strip())


def _local(url: str) -> bool:
    """A path to a file on the author's computer, not an address. "C:" is a disk, not a scheme."""
    return bool(url) and not re.match(r"(?!file:|attachment:)[a-z][a-z0-9+.-]+:|//|#", url, re.IGNORECASE)


def _pictures_in(line: str) -> list[PictureRef]:
    """The pictures of a line that holds nothing else."""
    refs = []
    end = 0
    while match := _PICTURE.match(line, end):
        path = match["url"].strip("<>")
        if not _local(path):
            return []
        refs.append(PictureRef(path, plain_text(match["label"])))
        end = match.end()
    return [] if line[end:].strip() else refs


def cut_at_pictures(markdown: str) -> tuple[list[str | list[PictureRef]], list[str]]:
    """Cuts a text at the lines of pictures that lie in files next to it.

    Pictures of one paragraph come together. The second result is the paths of the pictures that
    stand inside a sentence, a list, a quote or a table and so cannot be cut out.
    """
    parts: list[str | list[PictureRef]] = []
    inside: list[str] = []
    text: list[str] = []
    joined = False  # the previous line was a line of pictures too

    def close() -> None:
        if any(line.strip() for line in text):
            parts.append("\n".join(text).strip("\n"))
        text.clear()

    for kind, lines in split(markdown):
        if kind is Kind.TEXT and (refs := _pictures_in(lines[0])):
            close()
            if joined:
                parts[-1].extend(refs)
            else:
                parts.append(refs)
            joined = True
            continue
        joined = False
        text += lines
        if kind is not Kind.CODE:
            found = (match["url"] for match in _IMAGE.finditer("\n".join(lines)) if not match["skip"])
            inside += [url.strip("<>") for url in found if url and _local(url.strip("<>"))]
    close()
    return parts, inside


def has_own_title(markdown: str) -> bool:
    """Whether "# Title" stands in a Markdown file before any other text."""
    first = next((part for part in cut_at_pictures(markdown)[0] if isinstance(part, str)), "")
    return re.match(r"\s*#[^\S\n]+\S", first) is not None


def shorten(text: str, limit: int) -> str:
    if len(text) <= limit:
        return text
    end = text.rfind(" ", 0, limit)
    if end < limit // 2:  # one huge word
        end = limit - 1
    return text[:end].rstrip(" ,.:;(«\"'—–-") + "…"


# --- Article --------------------------------------------------------------------------------------

_SENTENCE_CLOSED = re.compile(r"[.!?…:][\s*_~`»”\"')\]]*$")
_SENTENCE_BREAK = re.compile(r"[.!?…][»”\"')*_~]*+(\s++)(?![*_~\[«“\"(]*[a-zа-яєіїґ])")
_ABBREVIATION = re.compile(
    r"\b(?:\w{1,2}|вул|обл|просп|бул|буд|див|грн|тис|млн|млрд|напр|проф|стор|рис|табл)\.$", re.IGNORECASE
)


def _runs_on(last: Piece, first: Piece) -> bool:
    """Whether a message was cut in the middle of a sentence."""
    if first.kind is not Kind.TEXT or _SENTENCE_CLOSED.search(last.text):
        return False
    # List items often have no full stop at the end, so there only a small letter is a sign.
    return last.kind is Kind.TEXT or (
        last.kind in (Kind.LIST, Kind.QUOTE) and plain_text(first.text)[:1].islower()
    )


def _items(blocks: list[BlockView]) -> list[Piece | BlockView]:
    items: list[Piece | BlockView] = []
    has_text = False
    for block in blocks:
        if block.kind is not BlockKind.TEXT:
            items.append(block)
            continue
        pieces = parse(block.text)
        if not pieces:
            continue
        last = items[-1] if items else None
        if block.continues and isinstance(last, Piece) and _runs_on(last, pieces[0]):
            last.text += " " + pieces.pop(0).text
        elif has_text and pieces[0].kind is Kind.TEXT and (heading := subheading(pieces[0].text)):
            pieces[0] = Piece(Kind.HEADING, heading)
        items += pieces
        has_text = True
    return items


def _take_title(items: list[Piece | BlockView]) -> str:
    """The first line of the text. It leaves the body unless it is too long for a title."""
    index = next((i for i, item in enumerate(items) if isinstance(item, Piece)), None)
    if index is None or items[index].kind in (Kind.CODE, Kind.TABLE, Kind.RULE):
        return ""
    line, _, rest = items[index].text.partition("\n")
    title = plain_text(line)
    if title.endswith(".") and not title.endswith(".."):
        title = title[:-1]
    if title and len(title) <= MAX_TITLE:
        items[index : index + 1] = parse(rest)
    return title


def _first_sentences(paragraph: str) -> tuple[str, str] | None:
    """Whole sentences up to CUT_LEAD characters and the rest, never cut inside emphasis or a link."""
    if len(paragraph) > MAX_CUT:
        return None
    whole = plain_text(paragraph)
    best = None
    for match in _SENTENCE_BREAK.finditer(paragraph):
        if _ABBREVIATION.search(paragraph[max(0, match.start() - 9) : match.start() + 1]):
            continue
        head, rest = paragraph[: match.start(1)], paragraph[match.end() :]
        plain = plain_text(head)
        if len(plain) > CUT_LEAD:
            break
        # A mark without its pair stays in the plain text, so a bad cut changes it.
        if f"{plain} {plain_text(rest)}" == whole:
            best = head, rest
    return best


def _take_lead(items: list[Piece | BlockView]) -> tuple[str, bool]:
    """The first paragraph when nothing but media stands before it, and whether it loses links."""
    for index, item in enumerate(items):
        if isinstance(item, BlockView) or item.kind is Kind.RULE:
            continue
        without_links = re.sub(r"<?https?://\S+", "", _LINK.sub("", item.text))
        if item.kind is not Kind.TEXT or not re.search(r"\w", without_links):
            break
        plain = plain_text(item.text)
        if len(plain) <= MAX_LEAD:
            del items[index]
            return plain, bool(_LINK.search(item.text))
        if parts := _first_sentences(item.text):
            head, item.text = parts
            return plain_text(head), bool(_LINK.search(head))
        return shorten(plain, CUT_LEAD), False
    return "", False


def _without_images(text: str, own: Collection[str]) -> str:
    """The site shows only its own pictures: others become links, or text when there is no address."""

    def replace(match: re.Match[str]) -> str:
        if match["skip"] or match["url"] in own or (match["url"] is None and match["open"] is None):
            return match[0]
        # "!![a](b)" must not become "![a](b)".
        before = r"\!" * (len(match["bangs"]) - 1)
        if match["url"] is None:
            return before
        label, url = match["label"].strip(), match["url"].strip("<>")
        start, end = match.span()
        if text[max(0, start - 1) : start] == "[" and text.startswith("](", end):  # a picture in a link
            return before + (label or "фото")
        if not re.match(r"https?://", url, re.IGNORECASE):
            return before + label
        return f"{before}[{label or url}]({match['url']})"

    return _IMAGE.sub(replace, text)


def _clean(piece: Piece, own: Collection[str]) -> str:
    if piece.kind is Kind.CODE:
        return piece.text
    if piece.kind is Kind.QUOTE:
        return quoted("\n\n".join(_clean(inner, own) for inner in parse(unquoted(piece.text))))
    return _without_images(_TOP_HEADING.sub(r"\1##", piece.text), own)


def _plain(piece: Piece) -> str:
    if piece.kind is Kind.CODE:
        return " ".join(piece.text.split("\n", 1)[1].rpartition("\n")[0].split())
    return plain_text(piece.text)


def _image(block: BlockView, fallback: str) -> str:
    """Photos and videos use the same syntax. The part in quotes is the visible caption."""
    caption = " ".join(block.text.split())
    alt, visible = (re.sub(r'([\\\[\]"*_`<~&])', r"\\\1", text) for text in (caption or fallback, caption))
    return f'![{alt}]({block.url} "{visible}")' if visible else f"![{alt}]({block.url})"


def _sentence(text: str) -> str:
    return text if not text or text[-1] in ".!?…" else f"{text}."


def _description(title: str, lead: str, pieces: list[Piece]) -> str:
    text = lead
    if not text:
        piece = next((p for p in pieces if p.kind in (Kind.TEXT, Kind.LIST, Kind.QUOTE) and _plain(p)), None)
        if piece and piece.kind is Kind.LIST:
            text = "; ".join(plain_text(line).rstrip(".,;") for line in piece.text.splitlines())
        elif piece:
            text = _plain(piece)
    if len(text) < MIN_DESCRIPTION:
        text = f"{_sentence(title)} {text}".strip()
    if len(text) < MIN_DESCRIPTION:
        text = f"{_sentence(text)} {ABOUT}".strip()
    return shorten(text, MAX_DESCRIPTION)


def compose(blocks: list[BlockView], *, title: str | None, byline: Byline, category: str = "") -> Article:
    problems: list[str] = []
    warnings: list[str] = []
    media = [block for block in blocks if block.kind is not BlockKind.TEXT]
    items = _items(blocks)

    first_line = _take_title(items)
    title = " ".join((title or "").split())
    if not title and len(first_line) > MAX_TITLE:
        warnings.append(
            f"Перший рядок довший за {MAX_TITLE} символів, тому він лишився в тексті, а заголовок "
            "скорочено. Свій можна написати кнопкою під карткою («Заголовок» або «Ще», «Змінити заголовок»)."
        )
        first_line = shorten(first_line, SHORT_TITLE)
    title = title or first_line

    lead, loses_links = _take_lead(items)
    if loses_links:
        warnings.append(
            "Перший абзац стане вступом, а у вступі посилання не працюють. "
            "Щоб зберегти їх, перенесіть посилання в наступний абзац."
        )

    own = {block.url for block in media}
    paragraphs: list[str] = []
    parts: list[str | list[BlockView]] = []
    pieces: list[Piece] = []
    counts = {BlockKind.PHOTO: 0, BlockKind.VIDEO: 0}
    album = None
    for item in items:
        if isinstance(item, Piece):
            album = None
            if text := _clean(item, own):
                pieces.append(Piece(item.kind, text))
                paragraphs.append(text)
                parts.append(text)
            continue
        counts[item.kind] += 1
        name = f"{'фото' if item.kind is BlockKind.PHOTO else 'відео'} {counts[item.kind]}"
        image = _image(item, f"{title}: {name}" if title else name.capitalize())
        if item.album and item.album == album:
            paragraphs[-1] += "\n" + image
            parts[-1].append(item)
        else:
            paragraphs.append(image)
            parts.append([item])
        album = item.album

    if not blocks:
        problems.append("Чернетка порожня: додайте текст, фото або відео.")
    elif not title:
        problems.append("Додайте текст: перший рядок стане заголовком.")
    elif not lead and not paragraphs:
        problems.append("Поки що є лише заголовок: додайте текст, фото або відео.")

    visible = [lead, *map(_plain, pieces), *(block.text for block in media)]
    if found := forbidden("\n".join([title, *visible, byline.name, category])):
        fragments = ", ".join(f"«{fragment}»" for fragment in found[:MAX_FRAGMENTS])
        problems.append(f"Приберіть або замініть {fragments}: сайт не дозволяє таких слів.")

    words = len(re.findall(r"\w+(?:[-'’ʼ]\w+)*", "\n".join(visible)))
    return Article(
        title=title,
        lead=lead,
        description=_description(title, lead, pieces),
        body="\n\n".join(paragraphs),
        words=words,
        reading_minutes=max(1, ceil(words / WORDS_PER_MINUTE)),
        photos=counts[BlockKind.PHOTO],
        videos=counts[BlockKind.VIDEO],
        media={block.url: MediaInfo(block.width, block.height, block.poster_url) for block in media},
        parts=parts,
        problems=problems,
        warnings=warnings,
    )


# --- File -----------------------------------------------------------------------------------------

# JSON leaves these characters as they are, but YAML does not accept them.
_NOT_YAML = re.compile("[\x7f-\x9f\u2028\u2029\ufeff\ufffe\uffff]")


def _json(value: object) -> str:
    text = json.dumps(value, ensure_ascii=False)
    return _NOT_YAML.sub(lambda match: f"\\u{ord(match[0]):04x}", text)


def render_file(article: Article, *, byline: Byline, category: str, published: date, modified: date) -> str:
    header: dict[str, object] = {
        "title": article.title,
        "description": article.description,
        "lead": article.lead,
        "category": category,
        "datePublished": published.isoformat(),
        "dateModified": modified.isoformat(),
        "readingTimeMinutes": article.reading_minutes,
    }
    if byline.author_id:
        header["authorId"] = byline.author_id
    else:
        header["author"] = {"name": byline.name, "role": byline.role}
    header["media"] = {
        url: {"width": info.width, "height": info.height} | ({"poster": info.poster} if info.poster else {})
        for url, info in article.media.items()
    }
    header["keywords"] = []
    lines = "\n".join(f"{key}: {_json(value)}" for key, value in header.items())
    return f"---\n{lines}\n---\n\n{article.body}".rstrip() + "\n"
