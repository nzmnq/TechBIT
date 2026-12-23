"""Turns the text of a Telegram message into Markdown for an article."""

import re
import unicodedata
from datetime import datetime

from aiogram.types import MessageEntity
from aiogram.utils.text_decorations import TextDecoration

from app.articles.compose import CODE_SPAN, Kind, quoted, split, subheading, unquoted

# Until a line is finished, marks made from entities are kept as these characters. Unicode reserves
# them for internal use, so they cannot be mixed up with what the person typed.
_BOLD, _BOLD_END, _ITALIC, _ITALIC_END, _STRIKE, _STRIKE_END, _BRACKET, _HELD, _HELD_END = map(
    chr, range(0xFDD0, 0xFDD9)
)
_OPENING = _BOLD + _ITALIC + _STRIKE
_CLOSING = _BOLD_END + _ITALIC_END + _STRIKE_END
_MARKS = dict(zip(_OPENING + _CLOSING, ("**", "*", "~~") * 2, strict=True))
_INTERNAL = f"{_BOLD}-{_HELD_END}"
_FINAL = str.maketrans({**_MARKS, _BRACKET: "["})

_BULLET = re.compile(r"^(\s*)[•●▪◦]\s*")
# Marks of a list, a heading or a quote stay outside of the emphasis, or they stop working.
_LINE_START = re.compile(r"\s*(?:(?:>|[•●▪◦]|(?:[-*+]|#{1,6})\s)\s*)*")
_LINE_START_OR_NUMBER = re.compile(rf"{_LINE_START.pattern}(?:\d{{1,9}}[.)]\s+)?")
# "об`єкт": a backtick instead of the apostrophe, two of them would make a piece of code.
_APOSTROPHE = re.compile(r"(?<=[а-яіїєґ])`(?=[яюєї])", re.IGNORECASE)
# Code, addresses and characters already escaped stay as they are.
_KEEP = (
    rf"(?P<keep>\\[!-/:-@\[-`{{-~]|{CODE_SPAN}|\]\([^()\s]*\)"
    rf"|<?https?://[^\s<>{_INTERNAL}]+>?"
)
_NEEDS_ESCAPE = re.compile(
    rf"{_KEEP})"
    r"|<(?=[A-Za-z/!?])"
    r"|(?<!~)~(?!~)"
    rf"|!(?={_BRACKET})"  # "!" before a link would make it a picture
    rf"|\\(?=[{_INTERNAL}])"
)
_LONE_ASTERISK = re.compile(
    r"(?<=\d)\*(?=\d)"
    rf"|{_KEEP}"
    r"|^\s*\*\s"  # a list item
    rf"|\*\*(?=\S)(?:(?!\*\*(?!\*))[^{_INTERNAL}])++(?<=\S)\*\*(?!\*)"
    rf"|(?<!\w)\*(?=\S)[^*{_INTERNAL}]++(?<=\S)\*(?!\w))"
    r"|\*"
)
_PUNCTUATION_INSIDE = re.compile(rf"(?<![.,:;!?…])([.,:;!?…]++)([{_CLOSING}]++)(?=[{_OPENING}]*\w)")
_USELESS = re.compile("|".join(f"{a}{b}|{b}{a}" for a, b in zip(_OPENING, _CLOSING, strict=True)))


def _group(char: str) -> str:
    """How the parser of the site sees a neighbour of an emphasis mark."""
    if char.isspace():
        return "space"
    # It reads UTF-16 units, so an emoji outside the basic plane is not a symbol for it.
    if ord(char) <= 0xFFFF and (unicodedata.category(char)[0] in "PS" or _BOLD <= char <= _HELD_END):
        return "symbol"
    return "letter"


def _works(line: str, index: int) -> bool:
    """Whether the mark opens or closes emphasis by the rules of CommonMark."""
    char = _MARKS[line[index]][0]
    start, end = index, index + 1
    while start and _MARKS.get(line[start - 1], " ")[0] == char:
        start -= 1
    while end < len(line) and _MARKS.get(line[end], " ")[0] == char:
        end += 1
    run = line[start:end]
    if (
        line[index] in _ITALIC + _ITALIC_END
        and sum(len(_MARKS[mark]) for mark in run) > 3
        and any(mark in _OPENING for mark in run)
        and any(mark in _CLOSING for mark in run)
    ):
        return False  # too many asterisks between two words, the parser would pair them wrongly
    before = _group(line[start - 1]) if start else "space"
    after = _group(line[end]) if end < len(line) else "space"
    inside, outside = (after, before) if line[index] in _OPENING else (before, after)
    return inside == "letter" or (inside == "symbol" and outside != "letter")


def _broken_pair(line: str) -> tuple[int, int] | None:
    opened: list[int] = []
    for index, char in enumerate(line):
        if char in _OPENING:
            opened.append(index)
        elif char in _CLOSING:
            start = opened.pop()
            if not (_works(line, start) and _works(line, index)):
                return start, index
    return None


def _settle(line: str) -> str:
    """Leaves only the emphasis that will work: asterisks around words are worse than plain text."""
    line = _PUNCTUATION_INSIDE.sub(r"\2\1", line)
    while True:
        line, changes = _USELESS.subn("", line)
        if changes:
            continue
        pair = _broken_pair(line)
        if pair is None:
            return line
        start, end = pair
        line = line[:start] + line[start + 1 : end] + line[end + 1 :]


def _around(value: str, before: str, after: str, line_start: re.Pattern[str] = _LINE_START_OR_NUMBER) -> str:
    """Wraps every line on its own, spaces stay outside."""
    lines = []
    for line in value.split("\n"):
        start = line_start.match(line).end()
        text = line[start:].rstrip()
        if text and not text.startswith("|"):  # a table row
            line = f"{line[:start]}{before}{text}{after}{line[start + len(text) :]}"
        lines.append(line)
    return "\n".join(lines)


class _Message(TextDecoration):
    def __init__(self) -> None:
        self.held: list[str] = []

    def convert(self, text: str, entities: list[MessageEntity]) -> str:
        # Every replaced character is one UTF-16 unit, as before: offsets stay correct.
        text = re.sub(f"[{_INTERNAL}]", " ", text)
        # The outer entity must come first.
        entities = sorted(entities, key=lambda entity: (entity.offset, -entity.length))
        return self._layout(self.unparse(text, entities))

    def _layout(self, markdown: str, *, in_quote: bool = False) -> str:
        """One line is one paragraph; lists, quotes, tables and code stay whole."""
        result = ""
        last = None
        blank = False
        for kind, lines in split(markdown):
            if kind is Kind.BLANK:
                blank = True
                continue
            if kind in (Kind.CODE, Kind.RULE):
                part = "\n".join(lines)
            elif kind is Kind.QUOTE:
                part = quoted(self._layout(unquoted("\n".join(lines)), in_quote=True))
            else:
                if kind is not Kind.LIST or last is not Kind.LIST:
                    lines[0] = lines[0].lstrip()  # four spaces would make it code
                part = "\n".join(map(self._finish, lines))
                # The first line may be the title of the article.
                if kind is Kind.TEXT and result and not in_quote:
                    part = subheading(part) or part
            same_list = kind is last is Kind.LIST and not blank
            result += ("\n" if same_list else "\n\n" if result else "") + part
            last, blank = kind, False
        return result

    def _finish(self, line: str) -> str:
        line = _APOSTROPHE.sub("’", _BULLET.sub(r"\1- ", line.rstrip()))
        # "50*30*20 mm" and "100*" are not emphasis, "*text*" is.
        for pattern in (_LONE_ASTERISK, _NEEDS_ESCAPE):
            line = pattern.sub(lambda match: match["keep"] or "\\" + match[0], line)
        line = _settle(line).translate(_FINAL)
        return re.sub(f"{_HELD}(\\d+){_HELD_END}", lambda match: self.held[int(match[1])], line)

    def _hold(self, markdown: str) -> str:
        """Hides finished Markdown from everything that works with typed text."""
        self.held.append(markdown)
        return f"{_HELD}{len(self.held) - 1}{_HELD_END}"

    def quote(self, value: str) -> str:
        return value

    def bold(self, value: str) -> str:
        # "1. Зніміть колесо" in bold is a heading, not a list item.
        return _around(value, _BOLD, _BOLD_END, _LINE_START)

    def italic(self, value: str) -> str:
        return _around(value, _ITALIC, _ITALIC_END)

    def strikethrough(self, value: str) -> str:
        return _around(value, _STRIKE, _STRIKE_END)

    def link(self, value: str, link: str) -> str:
        if not re.match(r"https?://|mailto:|tel:", link, re.IGNORECASE):
            return value  # tg:// addresses mean nothing on the site
        address = re.sub(r"[\s()<>\\]", lambda match: f"%{ord(match[0]):02X}", link)
        # Two addresses with "~" in the text of a link would be crossed out.
        text = re.sub(r"(?<!\\)[\[\]~]", r"\\\g<0>", value)
        return _around(text, _BRACKET, self._hold(f"]({address})"))

    def code(self, value: str) -> str:
        text = value.strip()
        if "\n" in text:
            return self.pre(value)
        if not text:
            return value
        ticks = "`" * (max(map(len, re.findall("`+", text)), default=0) + 1)
        space = " " if text[0] == "`" or text[-1] == "`" else ""
        start = value.index(text)
        return value[:start] + self._hold(f"{ticks}{space}{text}{space}{ticks}") + value[start + len(text) :]

    def pre(self, value: str) -> str:
        return self.pre_language(value, "")

    def pre_language(self, value: str, language: str) -> str:
        fence = "`" * max(3, max(map(len, re.findall("`+", value)), default=0) + 1)
        return f"\n{fence}{re.sub(r'[\s`]', '', language)}\n{value.rstrip('\n')}\n{fence}\n"

    def blockquote(self, value: str) -> str:
        return f"\n{quoted(value.strip('\n'))}\n"

    def expandable_blockquote(self, value: str) -> str:
        return self.blockquote(value)

    def underline(self, value: str) -> str:
        return value

    def spoiler(self, value: str) -> str:
        return value

    def custom_emoji(self, value: str, custom_emoji_id: str) -> str:
        return value

    def date_time(self, value: str, unix_time: int | datetime, date_time_format: str | None = None) -> str:
        return value


def to_markdown(text: str, entities: list[MessageEntity] | None) -> str:
    return _Message().convert(text, entities or [])
