import json
import re
import time
from datetime import date
from pathlib import Path

import pytest
import yaml
from aiogram.types import MessageEntity

from app.articles.assemble import Assembled, assemble
from app.articles.compose import (
    PictureRef,
    compose,
    cut_at_pictures,
    has_own_title,
    plain_text,
    render_file,
)
from app.articles.models import Block, BlockKind, Draft, MediaState, Status
from app.articles.types import Article, BlockView, Byline, MediaInfo
from app.telegram.markdown import to_markdown

TEAM = Byline(name="Команда TechBIT", role="Розробники WheelGuard")
BASE = "/media/articles/perevirka"


def text(markdown: str, **fields) -> BlockView:
    return BlockView(BlockKind.TEXT, text=markdown, **fields)


def message(typed: str, *bold: str) -> BlockView:
    """A Telegram message where some fragments are bold."""
    entities = [
        MessageEntity(
            type="bold",
            offset=len(typed[: typed.index(part)].encode("utf-16-le")) // 2,
            length=len(part.encode("utf-16-le")) // 2,
        )
        for part in bold
    ]
    return text(to_markdown(typed, entities))


def photo(number: int, caption: str = "", album: str | None = None) -> BlockView:
    return BlockView(
        BlockKind.PHOTO, caption, album=album, url=f"{BASE}/photo-{number}.webp", width=1600, height=1200
    )


def video(number: int, caption: str = "") -> BlockView:
    return BlockView(
        BlockKind.VIDEO,
        caption,
        url=f"{BASE}/video-{number}.mp4",
        poster_url=f"{BASE}/video-{number}-poster.webp",
        width=1280,
        height=720,
    )


def article(*blocks: BlockView, title: str | None = None, byline: Byline = TEAM, **fields) -> Article:
    return compose(list(blocks), title=title, byline=byline, **fields)


def sentences(count: int, words: int = 9) -> str:
    return " ".join("Гальма " + "гріються " * (words - 2) + f"вчора{n}." for n in range(count))


def test_whole_article():
    result = article(
        message("🚚 Як ми перевіряємо маточини.", "🚚 Як ми перевіряємо маточини."),
        message(
            "Перед рейсом водій витрачає на огляд п`ять хвилин. Розповідаємо, що саме він робить.\n"
            "Що потрібно\n• ключ на 32\n• термометр (до ~150 °C)\nПочинаємо з передньої осі.",
            "Що потрібно",
            "термометр",
        ),
        photo(1, "Маточина [ліва]\nпісля рейсу", album="7"),
        photo(2, album="7"),
        message("Коли зупинитися", "Коли зупинитися"),
        message("Маточина гаряча на дотик\n> Краще постояти годину\n\nІ не лийте воду!"),
        video(3, 'Звук "сухого" підшипника'),
    )
    assert result == Article(
        title="🚚 Як ми перевіряємо маточини",
        lead="Перед рейсом водій витрачає на огляд п’ять хвилин. Розповідаємо, що саме він робить.",
        description="Перед рейсом водій витрачає на огляд п’ять хвилин. Розповідаємо, що саме він робить.",
        body=rf"""## Що потрібно

- ключ на 32
- **термометр** (до \~150 °C)

Починаємо з передньої осі.

![Маточина \[ліва\] після рейсу]({BASE}/photo-1.webp "Маточина \[ліва\] після рейсу")
![🚚 Як ми перевіряємо маточини: фото 2]({BASE}/photo-2.webp)

## Коли зупинитися

Маточина гаряча на дотик

> Краще постояти годину

І не лийте воду!

![Звук \"сухого\" підшипника]({BASE}/video-3.mp4 "Звук \"сухого\" підшипника")""",
        words=46,
        reading_minutes=1,
        photos=2,
        videos=1,
        media={
            f"{BASE}/photo-1.webp": MediaInfo(1600, 1200),
            f"{BASE}/photo-2.webp": MediaInfo(1600, 1200),
            f"{BASE}/video-3.mp4": MediaInfo(1280, 720, f"{BASE}/video-3-poster.webp"),
        },
        parts=[
            "## Що потрібно",
            "- ключ на 32\n- **термометр** (до \\~150 °C)",
            "Починаємо з передньої осі.",
            [photo(1, "Маточина [ліва]\nпісля рейсу", album="7"), photo(2, album="7")],
            "## Коли зупинитися",
            "Маточина гаряча на дотик",
            "> Краще постояти годину",
            "І не лийте воду!",
            [video(3, 'Звук "сухого" підшипника')],
        ],
    )


def test_album_with_the_article_in_its_caption():
    # The service puts the text of an album after its media.
    result = article(
        photo(1, album="9"),
        photo(2, album="9"),
        text("Нова майстерня\n\nМи переїхали ближче до траси.\n\nЧекаємо на вас.", album="9"),
        photo(3),
    )
    assert (result.title, result.lead) == ("Нова майстерня", "Ми переїхали ближче до траси.")
    assert result.body == (
        f"![Нова майстерня: фото 1]({BASE}/photo-1.webp)\n![Нова майстерня: фото 2]({BASE}/photo-2.webp)\n\n"
        f"Чекаємо на вас.\n\n![Нова майстерня: фото 3]({BASE}/photo-3.webp)"
    )
    assert result.problems == result.warnings == []


def test_only_neighbours_of_one_album_are_joined():
    body = article(text("Т"), photo(1, album="1"), photo(2, album="2"), photo(3), photo(4)).body
    assert len(body.split("\n\n")) == 4


# --- Title


@pytest.mark.parametrize(
    ("first_line", "title"),
    [
        ("**Гальма.**", "Гальма"),
        ("# Гальма і `ABS` #", "Гальма і ABS"),
        ("\n\n> [Гальма](https://x.ua) ~~старі~~ *нові*", "Гальма старі нові"),
        ("Далі буде...", "Далі буде..."),
        (r"Ціна \<b> 50\*30 snake_case_name", "Ціна <b> 50*30 snake_case_name"),
        ("5 причин", "5 причин"),
        ("Гальма\n=====", "Гальма"),
        ("я" * 120, "я" * 120),
    ],
)
def test_title_is_the_first_line(first_line, title):
    result = article(text(f"{first_line}\n\nТекст статті."))
    assert (result.title, result.lead, result.body, result.warnings) == (title, "Текст статті.", "", [])


def test_long_first_line_is_a_paragraph():
    line = "Учора на трасі Київ — Одеса водій помітив дим з-під заднього колеса, зупинився, " + "і чекав " * 9
    result = article(message(line + "\nДалі текст."))
    assert result.title == line[:89] + "…"
    assert result.title.endswith(" чекав і…")
    assert result.lead == line.strip()
    assert result.body == "Далі текст."
    assert "«Заголовок»" in result.warnings[0]


def test_title_set_by_the_person():
    result = article(text("Перший рядок\n\nТекст."), title="  Свій   заголовок ")
    assert (result.title, result.lead, result.body) == ("Свій заголовок", "Текст.", "")
    long_line = article(text("слово " * 30), title="Свій")
    assert (long_line.title, long_line.lead, long_line.warnings) == ("Свій", ("слово " * 30).strip(), [])


def test_problems():
    no_title = "Додайте текст: перший рядок стане заголовком."
    assert article().problems == ["Чернетка порожня: додайте текст, фото або відео."]
    assert article(photo(1)).problems == article(text(" \n"), photo(1)).problems == [no_title]
    assert article(photo(1)).body == f"![Фото 1]({BASE}/photo-1.webp)"
    assert article(text("```\nx = 1\n```")).problems == [no_title]
    assert article(text("Лише заголовок")).problems == article(text("А"), title="Б").problems
    assert "лише заголовок" in article(text("Лише заголовок")).problems[0]
    assert article(text("Заголовок"), photo(1)).problems == []
    assert article(photo(1), title="Заголовок").problems == []


# --- Joining messages


@pytest.mark.parametrize(
    ("first", "second", "body"),
    [
        ("Водій зупинився на", "узбіччі. Далі", "Водій зупинився на узбіччі. Далі"),
        ("Водій зупинився.", "Далі поїхав", "Водій зупинився.\n\nДалі поїхав"),
        ("Він сказав **«Стій!»**", "Далі поїхав", "Він сказав **«Стій!»**\n\nДалі поїхав"),
        ("Беремо", "- ключ", "Беремо\n\n- ключ"),
        ("- ключ на", "тридцять два", "- ключ на тридцять два"),
        ("- ключ", "Далі", "- ключ\n\nДалі"),
        ("## Розділ", "текст", "## Розділ\n\nтекст"),
        ("```\nкод", "далі", "```\nкод\n```\n\nдалі"),
    ],
)
def test_second_half_of_a_long_message(first, second, body):
    start = "Т\n\nВступ.\n\n"
    assert article(text(start + first), text(second, continues=True)).body == body
    assert article(text(start + first), photo(1), text("далі", continues=True)).body.endswith("\n\nдалі")


def test_bold_message_is_a_subheading():
    assert article(text("Т"), text("**Розділ**\n\nТекст")).body == "## Розділ\n\nТекст"
    assert article(text("Т"), text("**Готово!**\n\nТекст")).lead == "Готово!"


# --- Lead


def test_lead_may_come_from_a_later_message():
    result = article(text("Т"), photo(1), text("**Важливий** [абзац](https://x.ua)."), text("Ще."))
    assert result.lead == "Важливий абзац."
    assert result.body == f"![Т: фото 1]({BASE}/photo-1.webp)\n\nЩе."
    assert "посилання" in result.warnings[0]


@pytest.mark.parametrize(
    "body",
    [
        "## Розділ\n\nТекст",
        "- пункт\n\nТекст",
        "> цитата\n\nТекст",
        "| а | б |\n|---|---|\n| 1 | 2 |\n\nТекст",
        "```\nкод\n```\n\nТекст",
        "https://youtu.be/abc\n\nТекст",
    ],
)
def test_no_lead_after_other_blocks(body):
    result = article(text(f"Т\n\n{body}"))
    assert (result.lead, result.body) == ("", body)


def test_long_paragraph_gives_its_first_sentences():
    paragraph = sentences(8)
    assert len(paragraph) > 500
    result = article(text(f"Т\n\n{paragraph}"))
    assert f"{result.lead} {result.body}" == paragraph
    assert 300 < len(result.lead) <= 400
    assert result.lead.endswith(".")


def test_long_paragraph_is_not_cut_inside_emphasis_or_after_an_abbreviation():
    start = "Рейс почався на вул. Городоцькій у м. Львів. "
    result = article(text(f"Т\n\n{start}**{sentences(8)}** Кінець."))
    assert result.lead == start.strip()
    assert result.body == f"**{sentences(8)}** Кінець."


def test_paragraph_without_a_clean_cut_stays_in_the_body():
    paragraph = f"**{sentences(8)}**"
    result = article(text(f"Т\n\n{paragraph}"))
    assert result.body == paragraph
    assert result.lead.endswith("…")
    assert len(result.lead) <= 400
    assert "*" not in result.lead


# --- Description


@pytest.mark.parametrize(
    ("markdown", "description"),
    [
        ("Гальма\n\n" + "слово " * 40, "слово " * 25 + "слово…"),
        (
            "Гальма\n\nКоротко.",
            "Гальма. Коротко. Матеріал команди TechBIT, яка розробляє систему WheelGuard.",
        ),
        (
            "Що взяти в рейс?\n\n## Список\n\n- ключ;\n- **домкрат**.\n- мастило",
            "Що взяти в рейс? ключ; домкрат; мастило. "
            "Матеріал команди TechBIT, яка розробляє систему WheelGuard.",
        ),
    ],
)
def test_description(markdown, description):
    result = article(text(markdown))
    assert result.description == description
    assert 40 <= len(result.description) <= 160


@pytest.mark.parametrize("blocks", [[], [text("А")], [photo(1)], [text("Т\n\nОк " + "а" * 300)]])
def test_description_length_is_always_valid(blocks):
    assert 40 <= len(article(*blocks).description) <= 160


# --- Body


def test_top_headings_are_demoted():
    body = "# Один\n\n### Три\n\n> # У цитаті\n\n```\n# код\n```\n\n#тег"
    assert article(text(f"Т\n\n{body}")).body == body.replace("# Один", "## Один").replace("# У", "## У")
    assert article(text("Т\n\nВступ.\n\nРозділ\n===\nтекст")).body == "## Розділ\n\nтекст"


@pytest.mark.parametrize(
    ("typed", "body"),
    [
        ("![кіт](https://x.ua/a.png)", "[кіт](https://x.ua/a.png)"),
        ('![](https://x.ua/a_(1).png "назва")', "[https://x.ua/a_(1).png](https://x.ua/a_(1).png)"),
        ("![кіт](file:///a.png) і ![пес](data:image/png;base64,AA)", "кіт і пес"),
        ("[![кіт](https://x.ua/a.png)](https://x.ua)", "[кіт](https://x.ua)"),
        ("![кіт][1]\n\n[1]: https://x.ua/a.png", "[кіт][1]\n\n[1]: https://x.ua/a.png"),
        ("Ого!![кіт](https://x.ua/a.png)", r"Ого\![кіт](https://x.ua/a.png)"),
        (r"\\![кіт](https://x.ua/a.png)", r"\\[кіт](https://x.ua/a.png)"),
        (r"`![кіт](a.png)` \![кіт](https://x.ua)", r"`![кіт](a.png)` \![кіт](https://x.ua)"),
        ("```\n![кіт](https://x.ua/a.png)\n```", "```\n![кіт](https://x.ua/a.png)\n```"),
        ("> ![кіт](https://x.ua/a.png)", "> [кіт](https://x.ua/a.png)"),
        (f"![кіт]({BASE}/photo-1.webp)", f"![кіт]({BASE}/photo-1.webp)"),
    ],
)
def test_foreign_pictures_become_links(typed, body):
    result = article(text(f"Т\n\nВступ.\n\n{typed}"), photo(1))
    assert result.body == f"{body}\n\n![Т: фото 1]({BASE}/photo-1.webp)"


def test_words_and_reading_time():
    long_text = "Т\n\nП’ять слів у вступі тут.\n\n" + "слово " * 200
    result = article(text(long_text), photo(1, "Два слова"), photo(2))
    assert (result.words, result.reading_minutes) == (207, 2)


def test_forbidden_words_are_named_once():
    result = article(
        text("Пілотний проєкт\n\nНаш **MVP** готовий.\n\nПлата `ESP32`, MVP."),
        photo(1, "Енкодер"),
        byline=Byline(name="Осьовик", role=""),
    )
    assert result.problems == [
        "Приберіть або замініть «Пілотний», «MVP», «ESP32», «Енкодер», «Осьовик»: "
        "сайт не дозволяє таких слів."
    ]


def test_forbidden_words_in_the_category():
    assert not article(text("Гальма\n\nТекст."), category="Поради").problems
    assert "«ESP32»" in article(text("Гальма\n\nТекст."), category="Плата ESP32").problems[0]


def test_plain_text():
    assert plain_text("**а *б* в** _г_ __д__ ~~е~~ ***є***") == "а б в г д е є"
    assert plain_text(r"\*а\* `**б**` 5 * 6 [в \[г\]](https://x.ua/(1))") == "*а* **б** 5 * 6 в [г]"
    assert plain_text("## Де <https://x.ua> ##") == "Де https://x.ua"


# --- Hostile input

UNITS = [
    *("**a ", "__a ", "~~a ", "*a ", "_a ", "***a ", "*", "_", "~", "**", "`", "`a", "`` ` "),
    *("[", "![", "](", "[](", "![](", "[a](b ", '[a](b "', "![a](u)", "[![a](u)](v) "),
    *("!", "!!a", "<", "<a ", "\\", "\\`", " ", "\n", " \n", "\t", "a\n", "=\n", "a\n=\n"),
    *("|", "| ", "|-", "a|b\n-|-\n", "- ", "-\n", "- a\n", "* + ", "1. ", "1. a\n", "```\n"),
    *("> ", ">> ", ">", "> a\n", "# ", "# #", "# a\n", "https://a ", "п`я", "5*"),
    *("a.", "a. ", "А. ", "Абв. ", ". ", "пілот", "пілот ", "парне ", "1 "),
]


@pytest.mark.parametrize("unit", UNITS)
def test_hostile_text_is_fast_and_does_not_fail(unit):
    hostile = (unit * 100_000)[:100_000]
    started = time.perf_counter()
    for start in ("", "Т\n\n", "Т\n\n[](", "Т\n\n# "):
        article(text(f"{start}{hostile}x"), photo(1, hostile[:1000]))
    to_markdown(hostile, None)
    assert time.perf_counter() - started < 4  # five texts, usually well under a second


def test_depth_is_limited():
    body = article(text("Т\n\nВступ.\n\n" + ">> " * 33_000 + "а\n\n" + "- > " * 9 + "б")).body
    assert body == "> > > > > > а\n\n- > - > - > б"


# --- File


def load(file: str) -> tuple[dict, str]:
    _, header, body = re.split(r"^---$\n?", file, maxsplit=2, flags=re.MULTILINE)
    return yaml.safe_load(header), body


def render(result: Article, byline: Byline = TEAM) -> str:
    return render_file(
        result, byline=byline, category="Новини", published=date(2026, 12, 23), modified=date(2026, 12, 24)
    )


def test_file():
    file = render(article(text("Гальма\n\nВступ про гальма вантажівок узимку й улітку.\n\nТекст."), video(2)))
    expected = f"""---
title: "Гальма"
description: "Вступ про гальма вантажівок узимку й улітку."
lead: "Вступ про гальма вантажівок узимку й улітку."
category: "Новини"
datePublished: "2026-12-23"
dateModified: "2026-12-24"
readingTimeMinutes: 1
author: {{"name": "Команда TechBIT", "role": "Розробники WheelGuard"}}
media: {{"{BASE}/video-2.mp4": {{"width": 1280, "height": 720, "poster": "{BASE}/video-2-poster.webp"}}}}
keywords: []
---

Текст.

![Гальма: відео 1]({BASE}/video-2.mp4)
"""
    assert file == expected


@pytest.mark.parametrize(
    "title",
    [
        'Гальма "Knorr": ціна #1 \\ --- {а} [б] % @',
        "---",
        "--- js",
        "'лапки' і \\\" та \\n",
        "key: value # comment",
        "null",
        "Керівні \x7f\x85\u2028\ufeff символи 🔥",
    ],
)
def test_any_title_is_safe_in_the_file(title):
    result = article(text("Перший\n\nТекст.\n\n---\n\nДалі."), title=title)
    header, body = load(render(result, Byline("Назарій", "", "nazarii")))
    assert header["title"] == result.title
    assert header["description"] == result.description
    assert (header["authorId"], "author" in header) == ("nazarii", False)
    assert body == "\n---\n\nДалі.\n"
    assert header["media"] == {} and header["keywords"] == []


def test_file_without_a_body_ends_with_one_newline():
    file = render(article(text("Гальма\n\nВступ.")))
    assert file.endswith("keywords: []\n---\n")
    assert json.loads(file.split("title: ")[1].split("\n")[0]) == "Гальма"


@pytest.mark.parametrize(
    ("markdown", "parts", "inside"),
    [
        ("А\n\n![x](f/1.jpg)\n\nБ", ["А", [("f/1.jpg", "x")], "Б"], []),
        (
            "А\n![](1.jpg) ![](2.jpg)\n![](3.jpg)\nБ",
            ["А", [("1.jpg", ""), ("2.jpg", ""), ("3.jpg", "")], "Б"],
            [],
        ),
        ("![](1.jpg)\n\n![](2.jpg)", [[("1.jpg", "")], [("2.jpg", "")]], []),
        (r"![*а* \*](<C:/мої фото/1.jpg> 'т')", [[("C:/мої фото/1.jpg", "а *")]], []),
        ("![](file:///a/1.jpg)", [[("file:///a/1.jpg", "")]], []),
        ("![](https://x.ua/1.jpg)", ["![](https://x.ua/1.jpg)"], []),
        ("![](data:image/png;base64,AA)", ["![](data:image/png;base64,AA)"], []),
        ("```\n![](1.jpg)\n```\n`![](2.jpg)`", ["```\n![](1.jpg)\n```\n`![](2.jpg)`"], []),
        ("- а ![](1.jpg)\n\n> ![](2.jpg)", ["- а ![](1.jpg)\n\n> ![](2.jpg)"], ["1.jpg", "2.jpg"]),
    ],
)
def test_text_is_cut_at_local_pictures(markdown, parts, inside):
    expected = [part if isinstance(part, str) else [PictureRef(*ref) for ref in part] for part in parts]
    assert cut_at_pictures(markdown) == (expected, inside)


@pytest.mark.parametrize(
    ("markdown", "own"),
    [
        ("# Назва\n\nТекст", True),
        ("\n\n#\tНазва", True),
        ("![Обкладинка](foto/a.jpg)\n\n# Назва", True),
        ("Текст\n\n# Назва", False),
        ("## Підзаголовок", False),
        ("#теґ і текст", False),
        ("#\n\nТекст", False),
        ("```\n# код\n```", False),
        ("![Обкладинка](foto/a.jpg)", False),
    ],
)
def test_title_of_a_file(markdown, own):
    assert has_own_title(markdown) is own


@pytest.mark.parametrize(
    "piece", ["![", "![](", "![](a)", "![](a) x", "![a](b ", "!", "\\", "- ![](a)\n", "![](a)\n"]
)
def test_cutting_is_fast_on_hostile_text(piece):
    started = time.perf_counter()
    cut_at_pictures(piece * (200_000 // len(piece)))
    assert time.perf_counter() - started < 2


def assembled(sent: str) -> Assembled:
    """TEXT is a file with places for a.jpg, b.jpg and c.jpg. A letter is a photo with this name, a digit
    is an ordinary photo, which has none. With "!" the photo has failed.
    """
    draft = Draft(id=1, status=Status.COLLECTING, category="Новини", blocks=[], cards=[])
    for number, name in enumerate(sent.split(), 1):
        block = Block(id=number, position=number * 10, kind=BlockKind.PHOTO, text="", continues=False)
        block.telegram_chat_id = block.width = block.height = 1
        block.media_state, block.file_path = MediaState.READY, f"1/{number}.webp"
        if name == "TEXT":
            block.kind, block.media_state = BlockKind.TEXT, None
            block.text = "# Назва\n\n" + "\n\n".join(f"![{n}]({n}.jpg)\n\nАбзац {n}." for n in "abc")
        elif name.endswith("!"):
            block.media_state, block.file_path = MediaState.FAILED, None
        if name[0].islower():
            block.file_name = f"{name[0]}.jpg"
        draft.blocks.append(block)
    return assemble(draft, Path("/media"))


@pytest.mark.parametrize(
    ("sent", "places", "spare"),
    [
        ("TEXT 1 2 3 4", "1 2 3", ""),
        # The same photos once more, now as files: all of them or only some. The others stay in their places.
        ("TEXT 1 2 3 a b c", "a b c", "1 2 3"),
        ("TEXT 1 2 3 b", "1 b 3", "2"),
        ("TEXT 1 2 3 4 c a", "a 2 c", "1 3 4"),
        ("1 2 3 TEXT a b c", "a b c", "1 2 3"),
        # Nothing was sent twice.
        ("TEXT 1 2 b", "1 b 2", ""),
        ("TEXT a 1 2 3", "a 1 2", "3"),
        # The first ordinary photo was removed after its file came.
        ("TEXT 2 3 a b", "a b 3", "2"),
        # What is left of several photos before the text is not a cover.
        ("1 2 3 TEXT a", "a 2 3", "1"),
        # One photo before the text is a cover.
        ("1 TEXT a b c", "a b c", ""),
        ("1 TEXT 2 3 4 b", "2 b 4", "3"),
        ("1 TEXT 2 3 b", "2 b 3", ""),
        # A failed photo gives its place to the one that was sent instead of it.
        ("TEXT 1 2! 3 4", "1 4 3", ""),
        ("TEXT 1! 2 3 4 b", "4 b 3", "2"),
        ("TEXT a b! c b", "a b c", ""),
        ("TEXT a b! c 1", "a 1 c", ""),
        ("TEXT 1 2! 3 b", "1 b 3", ""),
        ("1 TEXT a b! c", "a - c", ""),
    ],
)
def test_places_of_photos(sent, places, spare):
    made, names = assembled(sent), [name[0] for name in sent.split()]
    shown = dict(re.findall(r"!\[(\w)\]\(\S+/photo-(\d+)", made.article.body))
    assert " ".join(names[int(shown[n]) - 1] if n in shown else "-" for n in "abc") == places
    assert " ".join(names[number - 1] for number in made.spare) == spare


@pytest.mark.parametrize(
    ("sent", "offered"),
    [
        ("TEXT 1 2 3 4 b", "1 3 2 4"),
        # A second photo with the same name would take the place of the first one.
        ("TEXT a b c x a y", "x y"),
        # It stands in two places of the article.
        ("TEXT TEXT a! b c 1 2", "1 2"),
        # After the exchange the ordinary photo would take the place of the one that has failed.
        ("1 TEXT a b! c x y", "x y"),
    ],
)
def test_photos_that_can_change_places(sent, offered):
    assert " ".join(sent.split()[photo.block_id - 1] for photo in assembled(sent).movable) == offered


@pytest.mark.parametrize(
    ("sent", "is_guess"),
    [
        ("TEXT a b c", False),
        ("TEXT a b 1", False),
        ("TEXT a 1", True),
        ("TEXT a 1 2", True),
        ("TEXT 1 2 3 a b", True),
        ("TEXT a b! c 1", True),
        ("TEXT a! b! c 1 2", True),
    ],
)
def test_order_is_named_when_it_was_a_guess(sent, is_guess):
    warnings = assembled(sent).article.warnings
    assert any("стали на місця за порядком" in warning for warning in warnings) is is_guess


@pytest.mark.parametrize(
    ("sent", "remark"),
    [
        (
            "1 2 3 TEXT a b c",
            "3 фото без назв стоять на початку статті: у тексті для них немає місця. "
            "Якщо вони зайві, натисніть «Ще», а тоді «Прибрати фото без назв».",
        ),
        (
            "TEXT 1 2 3 b",
            "1 фото без назви стоїть у кінці статті: у тексті для нього немає місця. "
            "Якщо воно зайве, натисніть «Ще», а тоді «Прибрати фото без назв».",
        ),
        ("TEXT 1 2 3 TEXT a b c", "3 фото без назв стоять окремо: у тексті для них немає місця. "),
    ],
)
def test_remark_about_photos_without_a_place(sent, remark):
    assert any(warning.startswith(remark) for warning in assembled(sent).article.warnings)
