from datetime import UTC, datetime

import pytest

from app.collectors.normalize import (
    canonicalize_url,
    clean_text,
    content_hash,
    detect_language,
    parse_datetime,
    truncate,
)


class TestCleanText:
    def test_strips_tags_entities_and_whitespace(self):
        assert clean_text("<p>Hello&nbsp;<b>world</b>\n\n &amp; more</p>") == "Hello world & more"

    def test_empty_values(self):
        assert clean_text(None) == ""
        assert clean_text("") == ""

    def test_georgian_text_is_preserved(self):
        assert clean_text("  ქართული   ტექსტი ") == "ქართული ტექსტი"


class TestTruncate:
    def test_short_text_unchanged(self):
        assert truncate("short", 10) == "short"

    def test_cuts_at_word_boundary_with_ellipsis(self):
        out = truncate("one two three four five six seven", 20)
        assert out.endswith("…")
        assert len(out) <= 20
        assert "fiv" not in out  # no half words


class TestCanonicalizeUrl:
    @pytest.mark.parametrize(
        ("url", "expected"),
        [
            (
                "http://www.Example.ge/news/1/?utm_source=fb&b=2&a=1#top",
                "https://example.ge/news/1?a=1&b=2",
            ),
            ("https://example.ge/ka/article/5-x/", "https://example.ge/ka/article/5-x"),
            ("https://example.ge/", "https://example.ge/"),
            ("https://example.ge/a//b?fbclid=123", "https://example.ge/a/b"),
        ],
    )
    def test_canonical_forms(self, url, expected):
        assert canonicalize_url(url) == expected

    def test_www_and_trailing_slash_variants_collide(self):
        a = canonicalize_url("https://www.interpressnews.ge/en/article/1-a/")
        b = canonicalize_url("https://interpressnews.ge/en/article/1-a")
        assert a == b


class TestContentHash:
    def test_normalised_title_produces_same_hash(self):
        d = datetime(2026, 12, 12, tzinfo=UTC)
        assert content_hash("Hello  World", d, "x") == content_hash("hello world", d, "x")

    def test_same_title_on_different_days_differs(self):
        a = content_hash("Daily press review", datetime(2026, 12, 11, tzinfo=UTC))
        b = content_hash("Daily press review", datetime(2026, 12, 12, tzinfo=UTC))
        assert a != b


class TestDetectLanguage:
    @pytest.mark.parametrize(
        ("text", "lang"),
        [
            ("საქართველოს ეკონომიკა გაიზარდა", "ka"),
            ("Georgia's economy grew", "en"),
            ("Экономика Грузии выросла", "ru"),
            ("TBC ბანკმა მოგება გაზარდა", "ka"),  # mixed: Georgian dominant
            ("12345 !!!", "unknown"),
        ],
    )
    def test_scripts(self, text, lang):
        assert detect_language(text) == lang


class TestParseDatetime:
    @pytest.mark.parametrize(
        ("raw", "expected"),
        [
            ("2026-12-12T09:38:00+04:00", datetime(2026, 12, 12, 5, 38, tzinfo=UTC)),
            ("2026-12-12 19:38:00", datetime(2026, 12, 12, 15, 38, tzinfo=UTC)),  # naive => Tbilisi
            ("21:38 - 12.12.2026", datetime(2026, 12, 12, 17, 38, tzinfo=UTC)),
            ("12.12.2026 / 09:38", datetime(2026, 12, 12, 5, 38, tzinfo=UTC)),
            ("Tue, 08 Dec 2026 14:46:39 +0000", datetime(2026, 12, 8, 14, 46, 39, tzinfo=UTC)),
            (" 10 December 2026 ", datetime(2026, 12, 10, 8, 0, tzinfo=UTC)),
            ("10 დეკემბერი 2026", datetime(2026, 12, 10, 8, 0, tzinfo=UTC)),
            ("2026-12-12T00:00+04:00", datetime(2026, 12, 11, 20, 0, tzinfo=UTC)),
        ],
    )
    def test_formats(self, raw, expected):
        assert parse_datetime(raw) == expected

    @pytest.mark.parametrize("raw", [None, "", "not a date", "32 Foo 2026"])
    def test_unparseable_returns_none(self, raw):
        assert parse_datetime(raw) is None
