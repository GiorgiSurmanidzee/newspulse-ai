"""Concrete collectors, one per source, all sharing the BaseCollector interface."""

from urllib.parse import urljoin

import feedparser
from bs4 import BeautifulSoup

from app.collectors.base import BaseCollector, DiscoveredItem
from app.collectors.normalize import clean_text, parse_datetime


class BmGeCollector(BaseCollector):
    """bm.ge (Business Media Georgia). HTML listing at /category/all."""

    slug = "bm_ge"
    hosts = frozenset({"bm.ge"})
    listing_url = "https://bm.ge/category/all"

    async def discover(self) -> list[DiscoveredItem]:
        html = await self.http.get_text(self.listing_url)
        return parse_bm_listing(html)[: self.max_items]


def parse_bm_listing(html: str) -> list[DiscoveredItem]:
    soup = BeautifulSoup(html, "lxml")
    items: list[DiscoveredItem] = []
    seen: set[str] = set()
    container = soup.select_one(".more-news-content") or soup
    for title_link in container.select('a.bpg-web-caps[href*="/news/"]'):
        url = str(title_link["href"])
        if url in seen:
            continue
        seen.add(url)
        card = title_link.parent
        date_el = card.find("span") if card else None
        items.append(
            DiscoveredItem(
                url=url,
                title=clean_text(title_link.get_text(" ")),
                published_at=parse_datetime(date_el.get_text(" ")) if date_el else None,
            )
        )
    return items


class InterpressnewsCollector(BaseCollector):
    """interpressnews.ge, Georgian and English editions ("latest news" listing)."""

    hosts = frozenset({"interpressnews.ge"})

    def __init__(self, *args, lang: str = "ka", **kwargs) -> None:
        super().__init__(*args, **kwargs)
        self.lang = lang
        self.listing_url = f"https://www.interpressnews.ge/{lang}/latestnews/"

    async def discover(self) -> list[DiscoveredItem]:
        html = await self.http.get_text(self.listing_url)
        return parse_ipn_listing(html, self.lang)[: self.max_items]


class IpnKaCollector(InterpressnewsCollector):
    slug = "ipn_ka"

    def __init__(self, *args, **kwargs) -> None:
        super().__init__(*args, lang="ka", **kwargs)


class IpnEnCollector(InterpressnewsCollector):
    slug = "ipn_en"

    def __init__(self, *args, **kwargs) -> None:
        super().__init__(*args, lang="en", **kwargs)


def parse_ipn_listing(html: str, lang: str) -> list[DiscoveredItem]:
    soup = BeautifulSoup(html, "lxml")
    items: list[DiscoveredItem] = []
    seen: set[str] = set()
    for article in soup.find_all("article"):
        link = article.select_one(f'a[href^="/{lang}/article/"] h3')
        time_el = article.find("time")
        if not link or not time_el:
            continue
        anchor = link.find_parent("a")
        url = urljoin("https://www.interpressnews.ge", str(anchor["href"]))
        if url in seen:
            continue
        seen.add(url)
        items.append(
            DiscoveredItem(
                url=url,
                title=clean_text(link.get_text(" ")),
                published_at=parse_datetime(time_el.get("datetime") or time_el.get_text(" ")),
            )
        )
    return items


class GeostatCollector(BaseCollector):
    """geostat.ge press releases. The listing holds title + date; release content is
    in PDF/ZIP attachments, so no page fetch is needed (fetch_pages=False)."""

    slug = "geostat_en"
    hosts = frozenset({"geostat.ge"})
    fetch_pages = False
    listing_url = "https://www.geostat.ge/en/news"

    async def discover(self) -> list[DiscoveredItem]:
        html = await self.http.get_text(self.listing_url)
        return parse_geostat_listing(html)[: self.max_items]


def parse_geostat_listing(html: str) -> list[DiscoveredItem]:
    soup = BeautifulSoup(html, "lxml")
    items: list[DiscoveredItem] = []
    for card in soup.select("div.news-item"):
        link = card.select_one('a[href*="/single-news/"]')
        paragraphs = card.select(".news-text p")
        if not link or len(paragraphs) < 2:
            continue
        date_text, title = paragraphs[0].get_text(" "), paragraphs[1].get_text(" ")
        items.append(
            DiscoveredItem(
                url=str(link["href"]),
                title=clean_text(title),
                published_at=parse_datetime(date_text),
                category="Statistics",
                excerpt=f"Official statistical release by Geostat: {clean_text(title)}",
            )
        )
    return items


class ForbesGeorgiaCollector(BaseCollector):
    """forbes.ge official WordPress RSS feed. Uses the item description only
    (never `content:encoded`). The article page is fetched for a short lead."""

    slug = "forbes_ge"
    hosts = frozenset({"forbes.ge"})
    feed_url = "https://forbes.ge/feed/"

    async def discover(self) -> list[DiscoveredItem]:
        resp = await self.http.get(self.feed_url)
        return parse_forbes_feed(resp.content)[: self.max_items]


def parse_forbes_feed(content: bytes) -> list[DiscoveredItem]:
    feed = feedparser.parse(content)
    items: list[DiscoveredItem] = []
    for entry in feed.entries:
        tags = [t.get("term") for t in entry.get("tags", []) if t.get("term")]
        # WordPress adds a catch-all "all news" tag; prefer a specific category.
        category = next((t for t in tags if t not in ("ყველა სიახლე", "Uncategorized")), None)
        items.append(
            DiscoveredItem(
                url=entry.get("link", ""),
                title=clean_text(entry.get("title")),
                published_at=parse_datetime(entry.get("published")),
                category=category,
                excerpt=clean_text(entry.get("summary")),
            )
        )
    return [i for i in items if i.url]
