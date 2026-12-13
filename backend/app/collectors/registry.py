"""Source catalogue: the single place that lists which sources exist.

`display_excerpt` reflects our reading of each publisher's terms (see
docs/sources.md). Excerpts are only shown where reuse is explicitly permitted.
"""

from dataclasses import dataclass

from app.collectors.base import BaseCollector
from app.collectors.sources import (
    BmGeCollector,
    ForbesGeorgiaCollector,
    GeostatCollector,
    IpnEnCollector,
    IpnKaCollector,
)


@dataclass(frozen=True, slots=True)
class SourceSpec:
    slug: str
    name: str
    homepage_url: str
    feed_url: str
    method: str
    language: str
    display_excerpt: bool
    terms_url: str | None
    terms_note: str
    collector: type[BaseCollector]
    # One publisher can run several editions (Interpressnews KA + EN). Story coverage
    # counts publishers, so two editions of one outlet are never "two sources".
    publisher: str = ""
    publisher_name: str = ""


SOURCES: list[SourceSpec] = [
    SourceSpec(
        slug="bm_ge",
        name="Business Media Georgia (bm.ge)",
        homepage_url="https://bm.ge",
        feed_url="https://bm.ge/category/all",
        method="html",
        language="ka",
        display_excerpt=False,
        terms_url="https://bm.ge/about",
        terms_note=(
            "robots.txt allows crawling (Allow: /). No public reuse terms found, so all rights "
            "are assumed reserved: we show headline, our own summary and a link only."
        ),
        collector=BmGeCollector,
        publisher="bm.ge",
        publisher_name="Business Media Georgia",
    ),
    SourceSpec(
        slug="ipn_ka",
        name="Interpressnews (Georgian)",
        homepage_url="https://www.interpressnews.ge/ka/",
        feed_url="https://www.interpressnews.ge/ka/latestnews/",
        method="html",
        language="ka",
        display_excerpt=False,
        terms_url="https://www.interpressnews.ge/ka/article/234526-masalis-gamokenebis-pirobebi",
        terms_note=(
            "robots.txt allows crawling. Terms: publications are IPN's intellectual property; "
            "republishing requires a written agreement. We do not republish: headline, our own "
            "summary and a link only."
        ),
        collector=IpnKaCollector,
        publisher="interpressnews.ge",
        publisher_name="Interpressnews",
    ),
    SourceSpec(
        slug="ipn_en",
        name="Interpressnews (English)",
        homepage_url="https://www.interpressnews.ge/en/",
        feed_url="https://www.interpressnews.ge/en/latestnews/",
        method="html",
        language="en",
        display_excerpt=False,
        terms_url="https://www.interpressnews.ge/en/article/234526-masalis-gamokenebis-pirobebi",
        terms_note="Same publisher and terms as the Georgian edition.",
        collector=IpnEnCollector,
        publisher="interpressnews.ge",
        publisher_name="Interpressnews",
    ),
    SourceSpec(
        slug="geostat_en",
        name="National Statistics Office of Georgia (Geostat)",
        homepage_url="https://www.geostat.ge/en",
        feed_url="https://www.geostat.ge/en/news",
        method="html",
        language="en",
        display_excerpt=True,
        terms_url="https://geostat.ge/en/page/monacemta-gamoyenebis-pirobebi",
        terms_note=(
            "robots.txt allows everything. Terms of use permit downloading, using, copying and "
            "sharing data for commercial and non-commercial purposes with attribution to Geostat."
        ),
        collector=GeostatCollector,
        publisher="geostat.ge",
        publisher_name="Geostat",
    ),
    SourceSpec(
        slug="forbes_ge",
        name="Forbes Georgia",
        homepage_url="https://forbes.ge",
        feed_url="https://forbes.ge/feed/",
        method="rss",
        language="ka",
        display_excerpt=False,
        terms_url="https://forbes.ge",
        terms_note=(
            "robots.txt allows everything; official RSS feed. Site footer: 'All Rights Reserved' "
            "with no explicit excerpt licence: headline, our own summary and a link only."
        ),
        collector=ForbesGeorgiaCollector,
        publisher="forbes.ge",
        publisher_name="Forbes Georgia",
    ),
]

SOURCES_BY_SLUG = {s.slug: s for s in SOURCES}
ALLOWED_HOSTS: set[str] = {h for s in SOURCES for h in s.collector.hosts}
