"""Page address from a Ukrainian title."""

import re
import unicodedata

MAX_LENGTH = 80

# Resolution 55 of the Cabinet of Ministers of Ukraine, 27 January 2010.
_LETTERS = dict(
    zip(
        "абвгґдежзиіклмнопрстуфхцчшщ",
        "a b v h g d e zh z y i k l m n o p r s t u f kh ts ch sh shch".split(),
        strict=True,
    )
)
# These letters read differently at the start of a word.
_AT_START = {"є": "ye", "ї": "yi", "й": "y", "ю": "yu", "я": "ya"}
_INSIDE = {"є": "ie", "ї": "i", "й": "i", "ю": "iu", "я": "ia"}
_RUSSIAN = {"ё": "yo", "ы": "y", "э": "e"}
# Signs that are dropped. The backtick is a common replacement for the apostrophe.
_SILENT = re.compile(r"[ьъ'’ʼ‘`´]")


def slugify(title: str) -> str:
    """Latin letters, digits and single hyphens, up to MAX_LENGTH. May be empty."""
    text = _SILENT.sub("", unicodedata.normalize("NFC", title).lower())
    text = text.replace("зг", "zgh")
    latin = "".join(
        (_INSIDE if index and text[index - 1].isalpha() else _AT_START).get(char)
        or _LETTERS.get(char)
        or _RUSSIAN.get(char)
        or char
        for index, char in enumerate(text)
    )
    # Accented Latin letters lose their marks: "é" -> "e".
    latin = "".join(c for c in unicodedata.normalize("NFKD", latin) if not unicodedata.combining(c))
    slug = re.sub(r"[^a-z0-9]+", "-", latin.lower()).strip("-")
    if len(slug) > MAX_LENGTH:
        head = slug[: MAX_LENGTH + 1]
        slug = head.rpartition("-")[0] or head[:MAX_LENGTH]
    return slug
