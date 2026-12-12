"""Rule-based keyword monitoring (stored with method='rule', never labelled as AI).

Georgian is agglutinative: "ეკონომიკა" (economy) appears as "ეკონომიკის",
"ეკონომიკურ", ... so Georgian terms are matched as word *stems*: a final vowel
is dropped and any Georgian suffix is accepted. English terms match whole words
with an optional plural ending. Matching is case-insensitive via str.casefold().
"""

import re
from dataclasses import dataclass
from functools import lru_cache

from sqlalchemy import delete, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import ArticleKeywordMatch, MonitoringKeyword

_GEORGIAN_CHAR = re.compile(r"[Ⴀ-ჿᲐ-Ჿ]")
_GEORGIAN_FINAL_VOWELS = "აეიოუ"


@dataclass(frozen=True, slots=True)
class KeywordMatch:
    keyword_id: int
    mention_count: int
    in_title: bool
    relevance: float


def is_acronym(term: str) -> bool:
    """Short all-caps Latin terms ("IT", "EU", "TBC") are matched case-sensitively,
    otherwise "IT" would match the English pronoun "it"."""
    t = term.strip()
    return t.isascii() and t.isupper() and len(t) <= 5


@lru_cache(maxsize=1024)
def term_pattern(term: str) -> re.Pattern[str]:
    if is_acronym(term):
        return re.compile(rf"(?<![A-Za-z0-9]){re.escape(term.strip())}(?![A-Za-z])")
    term = term.casefold().strip()
    parts = [re.escape(p) for p in term.split()]
    if _GEORGIAN_CHAR.search(term):
        if len(parts[-1]) > 4 and parts[-1][-1] in _GEORGIAN_FINAL_VOWELS:
            parts[-1] = parts[-1][:-1]
        body = r"\s+".join(parts) + r"\w*"
        return re.compile(rf"(?<!\w){body}")
    body = r"\s+".join(parts)
    return re.compile(rf"(?<!\w){body}(?:s|es|'s)?(?!\w)")


def count_mentions(terms: list[str], text: str) -> int:
    folded = text.casefold()
    spans: set[tuple[int, int]] = set()
    for t in terms:
        if t.strip():
            haystack = text if is_acronym(t) else folded
            spans.update(m.span() for m in term_pattern(t).finditer(haystack))
    # Overlapping alias hits ("TBC" inside "TBC Bank") count once per start position.
    return len({start for start, _ in spans})


def match_keywords(
    keywords: list[tuple[int, list[str]]], title: str, body: str
) -> list[KeywordMatch]:
    """keywords: [(id, [term, *aliases])]. Returns one match per keyword found."""
    results = []
    for kw_id, terms in keywords:
        in_title = count_mentions(terms, title)
        in_body = count_mentions(terms, body)
        total = in_title + in_body
        if total == 0:
            continue
        # Simple, explainable relevance: title mentions weigh 3x, capped at 1.0.
        relevance = min(1.0, (3 * in_title + in_body) / 6)
        results.append(KeywordMatch(kw_id, total, in_title > 0, round(relevance, 3)))
    return results


async def load_active_keywords(session: AsyncSession) -> list[tuple[int, list[str]]]:
    rows = await session.execute(
        select(MonitoringKeyword.id, MonitoringKeyword.term, MonitoringKeyword.aliases).where(
            MonitoringKeyword.is_active.is_(True)
        )
    )
    return [(kid, [term, *(aliases or [])]) for kid, term, aliases in rows]


async def store_matches(
    session: AsyncSession, article_id: int, matches: list[KeywordMatch]
) -> None:
    await session.execute(
        delete(ArticleKeywordMatch).where(ArticleKeywordMatch.article_id == article_id)
    )
    if not matches:
        return
    await session.execute(
        insert(ArticleKeywordMatch).values(
            [
                {
                    "article_id": article_id,
                    "keyword_id": m.keyword_id,
                    "mention_count": m.mention_count,
                    "in_title": m.in_title,
                    "relevance": m.relevance,
                    "method": "rule",
                }
                for m in matches
            ]
        )
    )
