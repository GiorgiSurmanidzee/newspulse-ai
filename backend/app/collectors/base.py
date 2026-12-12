"""Collector interface and shared article-page parsing.

Each source implements `discover()` (list newest items). The default
`fetch_detail()` downloads the article page and extracts publisher metadata and a
short lead. The lead text lives only in memory: it is handed to the AI pipeline and
never persisted (see docs/sources.md for the content policy).
"""

import json
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from datetime import datetime
from typing import ClassVar

from bs4 import BeautifulSoup, Tag

from app.collectors.http import HttpClient
from app.collectors.normalize import clean_text, parse_datetime, truncate

EXCERPT_CHARS = 300


@dataclass(slots=True)
class DiscoveredItem:
    """A listing entry: enough to de-duplicate before fetching the page."""

    url: str
    title: str
    published_at: datetime | None = None
    category: str | None = None
    excerpt: str | None = None


@dataclass(slots=True)
class CollectedArticle:
    url: str
    title: str
    published_at: datetime
    excerpt: str | None = None
    category: str | None = None
    tags: list[str] = field(default_factory=list)
    # In-memory only. Never written to the database.
    lead_text: str = ""


@dataclass(slots=True)
class PageMeta:
    title: str | None = None
    description: str | None = None
    published_at: datetime | None = None
    section: str | None = None
    tags: list[str] = field(default_factory=list)
    lead_text: str = ""


class BaseCollector(ABC):
    """Shared interface. Subclasses set the class attributes and `discover()`."""

    slug: ClassVar[str]
    hosts: ClassVar[frozenset[str]]
    fetch_pages: ClassVar[bool] = True  # False when the listing already has everything

    def __init__(self, http: HttpClient, max_items: int = 25, lead_chars: int = 1500) -> None:
        self.http = http
        self.max_items = max_items
        self.lead_chars = lead_chars

    @abstractmethod
    async def discover(self) -> list[DiscoveredItem]:
        """Return the newest items from the source listing, newest first."""

    async def fetch_detail(self, item: DiscoveredItem) -> CollectedArticle:
        if not self.fetch_pages:
            return self._from_item(item)
        html = await self.http.get_text(item.url)
        meta = parse_article_page(html, self.lead_chars)
        published = item.published_at or meta.published_at
        if published is None:
            raise ValueError("No publication date found")
        description = meta.description or item.excerpt
        return CollectedArticle(
            url=item.url,
            title=clean_text(item.title or meta.title or ""),
            published_at=published,
            excerpt=truncate(description, EXCERPT_CHARS) if description else None,
            category=item.category or meta.section,
            tags=meta.tags,
            lead_text=meta.lead_text,
        )

    def _from_item(self, item: DiscoveredItem) -> CollectedArticle:
        if item.published_at is None:
            raise ValueError("No publication date found")
        return CollectedArticle(
            url=item.url,
            title=clean_text(item.title),
            published_at=item.published_at,
            excerpt=truncate(item.excerpt, EXCERPT_CHARS) if item.excerpt else None,
            category=item.category,
            lead_text=item.excerpt or "",
        )


# ---- generic article-page parsing --------------------------------------------
def _meta(soup: BeautifulSoup, *keys: str) -> str | None:
    for key in keys:
        tag = soup.find("meta", attrs={"property": key}) or soup.find("meta", attrs={"name": key})
        if isinstance(tag, Tag) and tag.get("content"):
            return clean_text(str(tag["content"]))
    return None


def _json_ld_article(soup: BeautifulSoup) -> dict:
    """Return the first schema.org NewsArticle/Article object, if any."""
    for script in soup.find_all("script", attrs={"type": "application/ld+json"}):
        try:
            data = json.loads(script.string or "")
        except (json.JSONDecodeError, TypeError):
            continue
        candidates = data if isinstance(data, list) else [data]
        expanded: list = []
        for c in candidates:
            if isinstance(c, dict) and "@graph" in c:
                expanded.extend(c["@graph"])
            else:
                expanded.append(c)
        for obj in expanded:
            if isinstance(obj, dict) and obj.get("@type") in (
                "NewsArticle",
                "Article",
                "ReportageNewsArticle",
            ):
                return obj
    return {}


def _lead_from_body(soup: BeautifulSoup, limit: int) -> str:
    """Pick the container with the most paragraph text and take its first `limit` chars."""
    for junk in soup(["script", "style", "nav", "header", "footer", "aside", "form", "noscript"]):
        junk.decompose()
    best_text, best_len = "", 0
    for container in soup.find_all(["article", "main", "div", "section"]):
        paragraphs = [clean_text(p.get_text(" ")) for p in container.find_all("p", recursive=True)]
        paragraphs = [p for p in paragraphs if len(p) > 40]
        text = " ".join(paragraphs)
        if len(text) > best_len:
            best_text, best_len = text, len(text)
    return best_text[:limit]


def parse_article_page(html: str, lead_chars: int = 1500) -> PageMeta:
    soup = BeautifulSoup(html, "lxml")
    ld = _json_ld_article(soup)
    tags_raw = ld.get("keywords") or []
    if isinstance(tags_raw, str):
        tags_raw = [t.strip() for t in tags_raw.split(",")]
    meta_tags = [
        clean_text(str(t["content"]))
        for t in soup.find_all("meta", attrs={"property": "article:tag"})
        if t.get("content")
    ]
    section = ld.get("articleSection")
    if isinstance(section, list):
        section = section[0] if section else None

    body = ld.get("articleBody")
    lead = clean_text(body)[:lead_chars] if isinstance(body, str) and body else ""
    if not lead:
        lead = _lead_from_body(soup, lead_chars)

    return PageMeta(
        title=clean_text(ld.get("headline")) or _meta(soup, "og:title"),
        description=clean_text(ld.get("description"))
        or _meta(soup, "og:description", "description"),
        published_at=parse_datetime(ld.get("datePublished"))
        or parse_datetime(_meta(soup, "article:published_time")),
        section=clean_text(section) or _meta(soup, "article:section"),
        tags=[t for t in dict.fromkeys([*map(str, tags_raw), *meta_tags]) if t][:15],
        lead_text=lead,
    )
