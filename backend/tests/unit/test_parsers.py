"""Offline parser tests against synthetic fixtures that mirror real markup."""

from datetime import UTC, datetime
from pathlib import Path

from app.collectors.base import parse_article_page
from app.collectors.sources import (
    parse_bm_listing,
    parse_forbes_feed,
    parse_geostat_listing,
    parse_ipn_listing,
)

FIXTURES = Path(__file__).parent.parent / "fixtures"


def read(name: str) -> str:
    return (FIXTURES / name).read_text(encoding="utf-8")


def test_bm_listing_parses_cards_and_skips_duplicates():
    items = parse_bm_listing(read("bm_listing.html"))
    urls = [i.url for i in items]
    assert len(urls) == len(set(urls)) == 3
    first = items[0]
    assert first.title == "სატესტო კომპანია ექსპორტს აფართოებს"  # newline collapsed
    assert first.published_at == datetime(2026, 12, 12, 17, 38, tzinfo=UTC)
    assert items[1].title == "Second & story"
    # A card without a date is kept: the date is taken from the article page later.
    assert items[2].published_at is None


def test_ipn_listing_requires_time_and_matching_language():
    items = parse_ipn_listing(read("ipn_listing.html"), "en")
    assert [i.url for i in items] == [
        "https://www.interpressnews.ge/en/article/100001-test-economy-grew/",
        "https://www.interpressnews.ge/en/article/100002-second/",
    ]
    assert items[0].title == "Test economy grew by 5%"
    assert items[0].published_at == datetime(2026, 12, 12, 5, 38, tzinfo=UTC)


def test_geostat_listing_skips_incomplete_cards():
    items = parse_geostat_listing(read("geostat_listing.html"))
    assert len(items) == 2
    assert items[0].title == "Harmonised Index of Consumer Prices (November, 2026)"
    assert items[0].url.endswith("/single-news/3926")
    assert items[0].category == "Statistics"
    assert items[0].published_at.date().isoformat() == "2026-12-10"


def test_forbes_feed_uses_description_not_full_content():
    items = parse_forbes_feed(read("forbes_feed.xml").encode())
    assert len(items) == 1  # the item without a link is dropped
    item = items[0]
    assert item.category == "ტექნოლოგიები"  # catch-all "all news" tag ignored
    assert item.published_at == datetime(2026, 12, 8, 14, 46, 39, tzinfo=UTC)
    assert "მოკლე აღწერა" in item.excerpt
    assert "FULL BODY" not in item.excerpt
    assert "<" not in item.excerpt


def test_article_page_prefers_json_ld_and_extracts_lead():
    meta = parse_article_page(read("ipn_article.html"), lead_chars=150)
    assert meta.title == "Test economy grew by 5%"
    assert meta.description == "Short publisher description of the test article."
    assert meta.section == "Economics"
    assert meta.published_at == datetime(2026, 12, 12, 5, 38, tzinfo=UTC)
    assert meta.tags[:2] == ["GDP", "Geostat"]
    assert meta.lead_text.startswith("The economy of the test country")
    assert "Navigation" not in meta.lead_text
    assert len(meta.lead_text) <= 150


def test_article_page_without_metadata_degrades_gracefully():
    meta = parse_article_page("<html><body><p>tiny</p></body></html>")
    assert meta.title is None
    assert meta.published_at is None
    assert meta.lead_text == ""
