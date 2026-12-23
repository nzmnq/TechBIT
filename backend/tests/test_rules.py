import re
from pathlib import Path

import pytest

from app.articles.rules import SITE_AUTHORS, SITE_PATTERNS, forbidden

WEBSITE = Path("/website")


def test_patterns_are_the_same_as_on_the_site():
    script = (WEBSITE / "scripts/verify-site.mjs").read_text()
    block = re.search(r"const FORBIDDEN_PATTERNS = \[\n(.*?)\n\];", script, re.DOTALL)[1]
    lines = [line.strip() for line in block.splitlines() if not line.strip().startswith("//")]
    literals = [re.fullmatch(r"/(.+)/([a-z]*),", line) for line in lines]
    assert all(literals), "the list has a line this test does not understand"
    assert [literal.groups() for literal in literals] == list(SITE_PATTERNS)


def test_authors_are_the_same_as_on_the_site():
    config = (WEBSITE / "src/lib/site-config.ts").read_text()
    block = re.search(r"export const TEAM_MEMBERS.*?= \[\n(.*?)\n\]", config, re.DOTALL)[1]
    assert tuple(re.findall(r"^\s*id: '([^']+)'", block, re.MULTILINE)) == SITE_AUTHORS


@pytest.mark.parametrize(
    ("text", "found"),
    [
        ("Звичайний текст про гальма.", []),
        ("Пілотний проєкт і ПІЛОТНИЙ запуск, наш MVP.", ["Пілотний", "MVP"]),
        ("Слово mvp малими літерами дозволене.", []),
        ("Плата на ESP32-S3, датчик", ["ESP32-S3"]),
        ("MVPшний", ["MVPшний"]),  # \b in JavaScript is ASCII-only
        ("ESP320", []),
        ("Метод парного\n порівняння коліс", ["парного порівняння"]),
        ("Система не запобігає аварії", ["запобігає"]),
        ("Сайт wheelguard.com.ua не наш", ["wheelguard.com.ua"]),
        ("Датчик 4-канальний", ["4-канальний"]),
    ],
)
def test_forbidden(text, found):
    assert forbidden(text) == found


def test_huge_word_is_not_quoted_whole():
    assert forbidden("пілот" * 20_000) == ["пілот"]
