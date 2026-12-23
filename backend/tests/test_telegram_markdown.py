import pytest
from aiogram.types import MessageEntity

from app.telegram.markdown import to_markdown


def size(text: str) -> int:
    return len(text.encode("utf-16-le")) // 2


def convert(*parts: str | tuple[str, str]) -> str:
    """Parts of a message: plain text or ("bold italic", text). Offsets are counted like in Telegram."""
    text = ""
    entities = []
    for part in parts:
        kinds, piece = part if isinstance(part, tuple) else ("", part)
        for kind in kinds.split():
            kind, _, value = kind.partition("=")
            extra = {"text_link": {"url": value}, "pre": {"language": value or None}}.get(kind, {})
            entities.append(MessageEntity(type=kind, offset=size(text), length=size(piece), **extra))
        text += piece
    return to_markdown(text, entities)


@pytest.mark.parametrize(
    ("parts", "markdown"),
    [
        ([""], ""),
        (["Текст ", ("bold", "жирний"), " і ", ("italic", "курсив")], "Текст **жирний** і *курсив*"),
        ([("strikethrough", "стара"), " нова ", ("code", "5 bar")], "~~стара~~ нова `5 bar`"),
        ([("bold italic", "обидва"), " разом"], "***обидва*** разом"),
        # An emoji takes two UTF-16 units
        (["🚚🔥 Рейс ", ("bold", "Львів — Одеса"), " 👍"], "🚚🔥 Рейс **Львів — Одеса** 👍"),
        (
            ["Дивіться ", ("text_link=https://t.me/a_(b)?q=1", "канал [1]"), "."],
            r"Дивіться [канал \[1\]](https://t.me/a_%28b%29?q=1).",
        ),
        # "!" with a link after it is the mark of a picture
        (["Увага!", ("text_link=https://x.ua", "тут")], r"Увага\![тут](https://x.ua)"),
        ([("text_link=tg://user?id=5", "Іван"), " писав"], "Іван писав"),
        ([("underline", "а"), " ", ("spoiler", "б"), " ", ("mention", "@techbit")], "а б @techbit"),
        ([("custom_emoji", "🔧"), " і ", ("date_time", "завтра")], "🔧 і завтра"),
        ([("code", "a`b"), " та ", ("code", "`")], "``a`b`` та `` ` ``"),
    ],
)
def test_entities(parts, markdown):
    assert convert(*parts) == markdown


@pytest.mark.parametrize(
    ("parts", "markdown"),
    [
        # Spaces and line breaks at the edges, several lines
        (["Це ", ("bold", " важливо "), "всім"], "Це  **важливо** всім"),
        (
            ["Початок\n", ("italic", "\nперший рядок \n\nдругий\n"), "кінець"],
            "Початок\n\n*перший рядок*\n\n*другий*\n\nкінець",
        ),
        (["а", ("bold", "  "), "б"], "а  б"),
        # By the rules of CommonMark `**Увага:**текст` would show its asterisks
        ([("bold", "Увага:"), "текст"], "**Увага**:текст"),
        (["слово", ("bold", "«так»"), " далі"], "слово«так» далі"),
        (["під", ("bold", "шип"), "ник"], "під**шип**ник"),
        # Telegram cuts overlapping entities into neighbours
        ([("bold", "раз"), ("bold italic", "два"), " три"], "**раз*два*** три"),
        # Marks of a list stay outside
        (
            ["Беремо:\n", ("italic", "• ключ\n1. домкрат\n- мастило")],
            "Беремо:\n\n- *ключ*\n1. *домкрат*\n- *мастило*",
        ),
    ],
)
def test_emphasis_is_always_valid(parts, markdown):
    assert convert(*parts) == markdown


def test_paragraphs_lists_quotes_and_tables():
    text = """Перший абзац
Другий абзац


    Третій з відступом
Беремо:
• ключ
●домкрат
▪ мастило
Порядок:
1. Зняти колесо
2. Перевірити
> цитата
> ще рядок
| Вісь | Тиск |
|---|---|
| 1 | 8,5 |
Кінець
---
## Далі"""
    expected = """Перший абзац

Другий абзац

Третій з відступом

Беремо:

- ключ
- домкрат
- мастило

Порядок:

1. Зняти колесо
2. Перевірити

> цитата
>
> ще рядок

| Вісь | Тиск |
|---|---|
| 1 | 8,5 |

Кінець

---

## Далі"""
    assert to_markdown(text, None) == expected


def test_quote_entity():
    assert (
        convert("Водій каже:\n", ("blockquote", "Гальма гріються\n• і вібрація"), "\nПеревірили.")
        == "Водій каже:\n\n> Гальма гріються\n>\n> - і вібрація\n\nПеревірили."
    )
    assert convert(("expandable_blockquote", "а\nб")) == "> а\n>\n> б"


def test_code_block_is_untouched():
    code = "# не заголовок\n\n\n• <b>x</b> ~5\n```\n    a*b"
    assert convert("Команда: ", ("pre=bash", code), " і далі") == (
        f"Команда:\n\n````bash\n{code}\n````\n\nі далі"
    )
    assert convert(("code", "рядок 1\nрядок 2")) == "```\nрядок 1\nрядок 2\n```"
    assert to_markdown("Лог\n```\n<i>\n\n~\n```\nкінець", None) == "Лог\n\n```\n<i>\n\n~\n```\n\nкінець"


@pytest.mark.parametrize(
    ("typed", "markdown"),
    [
        ("<b>тег</b> і a<b, але 3 < 5", r"\<b>тег\</b> і a\<b, але 3 < 5"),
        ("~5 км, десь ~10 хв", r"\~5 км, десь \~10 хв"),
        ("~~старе~~ і `<b> ~`", "~~старе~~ і `<b> ~`"),
        ("https://x.ua/~ivan <https://x.ua/~b>", "https://x.ua/~ivan <https://x.ua/~b>"),
        ("Кутник 50*30*20 мм, ціна 100*", r"Кутник 50\*30\*20 мм, ціна 100\*"),
        ("Це *курсив*, **жирний** і [сайт](https://x.ua/~a)", None),
        # A backtick instead of the apostrophe must not make code
        ("П`ять об`єктів", "П’ять об’єктів"),
        ("#гальма #TechBIT", None),
    ],
)
def test_typed_text(typed, markdown):
    assert to_markdown(typed, None) == (markdown or typed)


def test_bold_lines_are_subheadings():
    assert convert(
        ("bold", "Перевірка гальм"),
        "\n",
        ("bold", "Що потрібно\n1. Зніміть колесо\nНе поспішайте.\n• ключ"),
        "\n",
        ("bold", "Чому"),
        " так\n",
        ("bold", "д" * 121),
    ) == "\n\n".join(
        [
            "**Перевірка гальм**",  # may be the title of the article
            "## Що потрібно",
            "## 1. Зніміть колесо",
            "**Не поспішайте.**",
            "- **ключ**",
            "**Чому** так",
            f"**{'д' * 121}**",
        ]
    )
