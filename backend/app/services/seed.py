"""Idempotent reference data: sources (from the registry) and shared keywords."""

from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.collectors.registry import SOURCES
from app.models import MonitoringKeyword, Source

DEFAULT_KEYWORDS: list[dict] = [
    {
        "slug": "artificial-intelligence",
        "term": "Artificial Intelligence",
        "group": "topic",
        "aliases": ["AI", "ხელოვნური ინტელექტი", "ChatGPT", "OpenAI", "Anthropic", "Nvidia"],
    },
    {
        "slug": "technology",
        "term": "Technology",
        "group": "industry",
        "aliases": ["tech", "ტექნოლოგია", "ტექნოლოგიური", "IT"],
    },
    {
        "slug": "economy",
        "term": "ეკონომიკა",
        "group": "topic",
        "aliases": ["economy", "economic", "ეკონომიკური", "GDP", "მშპ"],
    },
    {"slug": "tbc", "term": "TBC", "group": "brand", "aliases": ["თიბისი", "TBC Bank"]},
    {
        "slug": "bank-of-georgia",
        "term": "Bank of Georgia",
        "group": "brand",
        "aliases": ["საქართველოს ბანკი", "BOG"],
    },
    {
        "slug": "tourism",
        "term": "Tourism",
        "group": "industry",
        "aliases": ["tourist", "ტურიზმი", "ტურისტი", "ტურისტული"],
    },
    {
        "slug": "startups",
        "term": "Startups",
        "group": "industry",
        "aliases": ["startup", "სტარტაპი", "Startup Georgia"],
    },
    {
        "slug": "investments",
        "term": "Investments",
        "group": "topic",
        "aliases": ["investment", "ინვესტიცია", "ინვესტიციები", "FDI"],
    },
    {
        "slug": "inflation",
        "term": "Inflation",
        "group": "topic",
        "aliases": ["ინფლაცია", "consumer prices", "სამომხმარებლო ფასები"],
    },
    {
        "slug": "energy",
        "term": "Energy",
        "group": "industry",
        "aliases": ["ენერგეტიკა", "ელექტროენერგია", "ჰესი", "HPP"],
    },
    {
        "slug": "national-bank",
        "term": "National Bank of Georgia",
        "group": "topic",
        "aliases": ["ეროვნული ბანკი", "NBG"],
    },
    {
        "slug": "european-union",
        "term": "European Union",
        "group": "topic",
        "aliases": ["EU", "ევროკავშირი", "ევროპის კავშირი"],
    },
    {
        "slug": "real-estate",
        "term": "Real Estate",
        "group": "industry",
        "aliases": ["უძრავი ქონება", "დეველოპერი"],
    },
    {
        "slug": "banking",
        "term": "Banking",
        "group": "industry",
        "aliases": ["bank", "ბანკი", "საბანკო", "სესხი", "loan"],
    },
]


async def seed_reference_data(session: AsyncSession) -> None:
    for spec in SOURCES:
        values = {
            "slug": spec.slug,
            "name": spec.name,
            "homepage_url": spec.homepage_url,
            "feed_url": spec.feed_url,
            "method": spec.method,
            "language": spec.language,
            "display_excerpt": spec.display_excerpt,
            "terms_url": spec.terms_url,
            "terms_note": spec.terms_note,
            "publisher": spec.publisher or spec.slug,
            "publisher_name": spec.publisher_name or spec.name,
        }
        stmt = insert(Source).values(enabled=True, **values)
        # Upsert keeps metadata current but never re-enables a source an operator disabled.
        await session.execute(stmt.on_conflict_do_update(index_elements=[Source.slug], set_=values))
    for kw in DEFAULT_KEYWORDS:
        stmt = insert(MonitoringKeyword).values(is_active=True, **kw)
        await session.execute(
            stmt.on_conflict_do_update(
                index_elements=[MonitoringKeyword.slug],
                set_={"term": kw["term"], "group": kw["group"], "aliases": kw["aliases"]},
            )
        )
    await session.commit()
