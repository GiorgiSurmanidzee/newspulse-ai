"""Deterministic query understanding for search (no model needed).

Turns a natural-language question such as "What happened in the Georgian technology
sector this week?" or "რა სიახლეებია ტექნოლოგიებში ამ კვირაში?" into:
- content terms (stop words removed),
- a safe Postgres tsquery string with prefix matching (handles Georgian suffixes),
- an optional time window ("this week", "today", "ამ კვირაში", ...).
"""

import re
from dataclasses import dataclass
from datetime import datetime, timedelta

from app.core.time import utcnow

_WORD = re.compile(r"[\w'-]+", re.UNICODE)
_GEORGIAN = re.compile(r"[Ⴀ-ჿ]")

EN_STOP = set(
    [
        "a",
        "an",
        "the",
        "of",
        "in",
        "on",
        "at",
        "to",
        "for",
        "from",
        "by",
        "with",
        "about",
        "and",
        "or",
        "but",
        "is",
        "are",
        "was",
        "were",
        "be",
        "been",
        "being",
        "what",
        "which",
        "who",
        "whom",
        "whose",
        "when",
        "where",
        "why",
        "how",
        "did",
        "does",
        "do",
        "has",
        "have",
        "had",
        "happen",
        "happened",
        "happening",
        "latest",
        "recent",
        "news",
        "new",
        "this",
        "that",
        "these",
        "those",
        "there",
        "their",
        "it",
        "its",
        "into",
        "most",
        "more",
        "received",
        "coverage",
        "media",
        "topics",
        "topic",
        "any",
        "some",
        "week",
        "weeks",
        "today",
        "yesterday",
        "month",
        "day",
        "days",
        "last",
        "past",
        "tell",
        "me",
        "show",
        "give",
        "find",
        "please",
        "georgia",
        "georgian",
        "sector",
        "developments",
        "development",
        "important",
        "were",
        "s",
    ]
)
KA_STOP = set(
    [
        "ხდება",
        "ხდებოდა",
        "გახდა",
        "რას",
        "რის",
        "რამ",
        "ამბები",
        "რა",
        "რომ",
        "და",
        "ამ",
        "ეს",
        "ის",
        "იყო",
        "არის",
        "იქნება",
        "რომელი",
        "რომელმა",
        "როგორ",
        "სად",
        "როდის",
        "ვინ",
        "რატომ",
        "თუ",
        "ან",
        "მაგრამ",
        "კვირაში",
        "კვირის",
        "კვირა",
        "დღეს",
        "გუშინ",
        "თვეში",
        "თვის",
        "ბოლო",
        "ახალი",
        "სიახლე",
        "სიახლეები",
        "სიახლეებია",
        "მნიშვნელოვანი",
        "გავრცელდა",
        "მიმართულებით",
        "შესახებ",
        "საქართველოში",
        "საქართველოს",
        "ქართული",
        "ქართულ",
        "მედიაში",
        "ყველაზე",
        "მეტი",
        "თემები",
        "თემა",
        "მოხდა",
    ]
)

TIME_WINDOWS: list[tuple[re.Pattern[str], int]] = [
    (re.compile(r"\btoday\b|დღეს", re.I), 1),
    (re.compile(r"\byesterday\b|გუშინ", re.I), 2),
    (re.compile(r"this week|past week|last week|ამ კვირ|ბოლო კვირ|კვირაში", re.I), 7),
    (re.compile(r"this month|past month|last month|ამ თვე|ბოლო თვე|თვეში", re.I), 30),
]


@dataclass(frozen=True, slots=True)
class ParsedQuery:
    terms: list[str]
    tsquery: str | None  # None when nothing searchable remains
    date_from: datetime | None


# Light suffix stripping, longest suffix first. The result is used as a tsquery
# *prefix* (term:*), so over-stripping only widens matches slightly; a minimum stem
# length keeps short words intact. Postgres has no Georgian stemmer, hence this.
_KA_SUFFIXES = (
    "ებისთვის",
    "ისთვის",
    "ებში",
    "ებზე",
    "ებით",
    "ების",
    "ები",
    "ის",
    "ში",
    "ზე",
    "ით",
    "ად",
    "მა",
    "ს",
)
_EN_SUFFIXES = (
    "ations",
    "ation",
    "ments",
    "ment",
    "ings",
    "ing",
    "ics",
    "ies",
    "ic",
    "es",
    "ed",
    "s",
    "y",
)
_MIN_STEM = 4


def stem(word: str) -> str:
    """ტექნოლოგიების / ტექნოლოგია -> ტექნოლოგ ; economic / economy -> econom."""
    georgian = bool(_GEORGIAN.search(word))
    for suffix in _KA_SUFFIXES if georgian else _EN_SUFFIXES:
        if word.endswith(suffix) and len(word) - len(suffix) >= _MIN_STEM:
            word = word[: -len(suffix)]
            break
    if georgian and len(word) > _MIN_STEM and word[-1] in "აეიოუ":
        word = word[:-1]  # nominative/stem vowel: ბანკი -> ბანკ
    return word


def parse_query(text: str, now: datetime | None = None) -> ParsedQuery:
    now = now or utcnow()
    days = next((d for pattern, d in TIME_WINDOWS if pattern.search(text)), None)
    words = [w.strip("'-").casefold() for w in _WORD.findall(text)]
    terms: list[str] = []
    for w in words:
        if len(w) < 2 or (w.isdigit() and len(w) < 4):
            continue
        if w in EN_STOP or w in KA_STOP:
            continue
        if w not in terms:
            terms.append(w)
    terms = terms[:8]
    lexemes = []
    for t in terms:
        clean = re.sub(r"[^\w]", "", stem(t))  # only word chars reach to_tsquery
        if clean:
            lexemes.append(f"{clean}:*")
    return ParsedQuery(
        terms=terms,
        tsquery=" | ".join(lexemes) if lexemes else None,
        date_from=now - timedelta(days=days) if days else None,
    )
