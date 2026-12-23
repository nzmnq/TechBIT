"""Rules of the site that an article must follow. Copies: tests compare them with the site."""

import re

# Ids of TEAM_MEMBERS in website/src/lib/site-config.ts.
SITE_AUTHORS: tuple[str, ...] = ("nazarii", "taras", "matvii")

# FORBIDDEN_PATTERNS in website/scripts/verify-site.mjs, written the same way: (source, flags).
# A page with any of them fails the check of the site build.
SITE_PATTERNS: tuple[tuple[str, str], ...] = (
    (r"\bESP32\b", "i"),
    (r"\bPCM1808\b", "i"),
    (r"\bMCP6022\b", "i"),
    (r"\bADS1118\b", "i"),
    (r"\bA7670\b", "i"),
    (r"\bMSP3525\b", "i"),
    (r"\bCoded PHY\b", "i"),
    (r"\bESP-NOW\b", "i"),
    (r"\bSDMMC\b", "i"),
    (r"\bJLCPCB\b", "i"),
    (r"Осьовик", "i"),
    (r"студенти", "i"),
    (r"курсова", "i"),
    (r"університет", "i"),
    (r"акселератор", "i"),
    (r"\bMVP\b", ""),
    (r"запобігає", "i"),
    (r"захищає", "i"),
    (r"пілот", "i"),
    (r"\bprevents\b", "i"),
    (r"парн(е|ого|им|ому)\s+порівнянн", "i"),
    (r"axle-pair", "i"),
    (r"\bdifferential\b", "i"),
    (r"асиметр", "i"),
    (r"\basymmetry\b", "i"),
    (r"симетричн(ий|о|е)\s+нагрів", "i"),
    (r"\bsymmetric\s+(heat|heating|braking)", "i"),
    (r"енкодер", "i"),
    (r"rotary\s+knob", "i"),
    (r"4-канальн", "i"),
    (r"4-channel", "i"),
    (r"1\s+(рамний\s+)?модуль\s+на\s+4", "i"),
    (r"1\s+(frame\s+)?module\s+per\s+4", "i"),
    (r"обрив(у)?\s+(кабел|сенсорн)", "i"),
    (r"open-cable", "i"),
    (r"lorem\s+ipsum", "i"),
    (r"lorem@ipsum", "i"),
    (r"wheelguard\.com\.ua", "i"),
)

# In JavaScript \b knows only ASCII letters: "MVPшний" has a boundary after "P".
_PATTERNS = tuple(
    re.compile(source.replace(r"\b", r"(?a:\b)"), re.IGNORECASE if "i" in flags else 0)
    for source, flags in SITE_PATTERNS
)
_WORD_REST = re.compile(r"[\w'’ʼ-]*")
_MAX_FRAGMENT = 60


def forbidden(text: str) -> list[str]:
    """Fragments the site does not allow, widened to whole words, unique, in order."""
    found = []
    for pattern in _PATTERNS:
        end = 0
        for match in pattern.finditer(text):
            if match.start() < end:  # the same word again
                continue
            start = match.start()
            while start > end and _WORD_REST.fullmatch(text[start - 1]):
                start -= 1
            end = _WORD_REST.match(text, match.end()).end()
            fragment = text[start:end] if end - start <= _MAX_FRAGMENT else match[0]
            found.append((start, " ".join(fragment.split())))
    unique: dict[str, str] = {}
    for _, fragment in sorted(found):
        unique.setdefault(fragment.casefold(), fragment)
    return list(unique.values())
