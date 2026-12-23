import pytest

from app.articles.slug import MAX_LENGTH, slugify


@pytest.mark.parametrize(
    ("title", "slug"),
    [
        # Examples from the resolution
        ("Згорани", "zghorany"),
        ("Розгон", "rozghon"),
        ("Єнакієве", "yenakiieve"),
        ("Їжакевич Кадиївка", "yizhakevych-kadyivka"),
        ("Йосипівка Стрий", "yosypivka-stryi"),
        ("Юрій Корюківка", "yurii-koriukivka"),
        ("Яготин Костянтин", "yahotyn-kostiantyn"),
        ("Ґалаґан Щербухи Гоща", "galagan-shcherbukhy-hoshcha"),
        ("Знам'янка", "znamianka"),
        # Signs and separators
        ("П’ять об`єктів, зʼїзд", "piat-obiektiv-zizd"),
        ("Івано-Франківськ і Нью-Йорк", "ivano-frankivsk-i-niu-york"),
        ("Чому горять гальма?! 5 причин — коротко", "chomu-horiat-halma-5-prychyn-korotko"),
        ("«Єврошина» та 🔥 (ремонт)", "yevroshyna-ta-remont"),
        ("  ---  ", ""),
        ("🔥🔥", ""),
        ("", ""),
        # Other alphabets
        ("Объём, эра и вывод", "obyom-era-y-vyvod"),
        ("Café WheelGuard 2.0", "cafe-wheelguard-2-0"),
        # macOS writes "й" and "ї" as two characters
        ("Зи\u0306 і\u0308жа", "zi-yizha"),
    ],
)
def test_slugify(title, slug):
    assert slugify(title) == slug


def test_long_title_is_cut_between_words():
    title = "Як водієві вчасно помітити перегрів маточини " * 4
    assert slugify(title) == "yak-vodiievi-vchasno-pomityty-perehriv-matochyny-yak-vodiievi-vchasno-pomityty"
    assert slugify("а" * 200) == "a" * MAX_LENGTH
    assert slugify("а" * 80 + " б") == "a" * 80
