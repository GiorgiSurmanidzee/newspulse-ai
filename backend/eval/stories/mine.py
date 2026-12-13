"""Build the candidate article pool for the story-clustering evaluation.

    uv run python -m eval.stories.mine [--ipn-ka-pages 14] [--ipn-en-pages 7]

Pool = articles already in the database (DATABASE_URL, plus EXTRA_DATABASE_URL, e.g. a
read-only production role) + older Interpressnews listing pages. For listing items the
article page is fetched once through HttpClient (robots.txt, allowlist, throttling) to
read the publisher's meta description, i.e. exactly the title + excerpt production
embeds. The pool (titles, URLs, excerpts) stays in eval/.cache, which is git-ignored;
only URLs and labels are committed (eval/stories/events.yaml).
"""

import argparse
import asyncio
import json
import os
from datetime import UTC, datetime

import asyncpg

from app.collectors.base import EXCERPT_CHARS, parse_article_page
from app.collectors.http import HttpClient
from app.collectors.normalize import canonicalize_url, truncate
from app.collectors.registry import ALLOWED_HOSTS
from app.collectors.sources import parse_bm_listing, parse_ipn_listing
from eval.run_eval import EVAL_DIR

POOL = EVAL_DIR / ".cache" / "story_pool.json"
PUBLISHER = {
    "ipn_ka": "interpressnews.ge",
    "ipn_en": "interpressnews.ge",
    "bm_ge": "bm.ge",
    "forbes_ge": "forbes.ge",
    "geostat_en": "geostat.ge",
}

SQL = """
SELECT a.canonical_url AS url, a.title, a.excerpt, a.published_at, s.slug
FROM articles a JOIN sources s ON s.id = a.source_id
"""


async def from_db(dsn: str) -> list[dict]:
    dsn = dsn.replace("postgresql+asyncpg://", "postgresql://")
    conn = await asyncpg.connect(dsn)
    try:
        rows = await conn.fetch(SQL)
    finally:
        await conn.close()
    return [
        {
            "url": r["url"],
            "title": r["title"],
            "excerpt": r["excerpt"],
            "published_at": r["published_at"].astimezone(UTC).isoformat(),
            "source": r["slug"],
        }
        for r in rows
    ]


async def from_listings(http: HttpClient, ka_pages: int, en_pages: int) -> list[dict]:
    jobs = [
        ("ipn_ka", f"https://www.interpressnews.ge/ka/latestnews/?page={p}")
        for p in range(1, ka_pages + 1)
    ]
    jobs += [
        ("ipn_en", f"https://www.interpressnews.ge/en/latestnews/?page={p}")
        for p in range(1, en_pages + 1)
    ]
    jobs.append(("bm_ge", "https://bm.ge/category/all"))
    items: list[dict] = []
    for source, url in jobs:
        html = await http.get_text(url)
        parsed = (
            parse_bm_listing(html) if source == "bm_ge" else parse_ipn_listing(html, source[-2:])
        )
        for it in parsed:
            if it.published_at:
                items.append(
                    {
                        "url": canonicalize_url(it.url),
                        "title": it.title,
                        "excerpt": None,
                        "published_at": it.published_at.astimezone(UTC).isoformat(),
                        "source": source,
                    }
                )
    return items


async def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--ipn-ka-pages", type=int, default=14)
    ap.add_argument("--ipn-en-pages", type=int, default=7)
    args = ap.parse_args()

    pool: dict[str, dict] = json.loads(POOL.read_text()) if POOL.exists() else {}
    for dsn in filter(None, [os.environ.get("DATABASE_URL"), os.environ.get("EXTRA_DATABASE_URL")]):
        for a in await from_db(dsn):
            pool.setdefault(a["url"], a)
    async with HttpClient(ALLOWED_HOSTS, "NewsPulseAI/1.0 (evaluation)") as http:
        for a in await from_listings(http, args.ipn_ka_pages, args.ipn_en_pages):
            pool.setdefault(a["url"], a)
        todo = [a for a in pool.values() if a["excerpt"] is None and not a.get("fetched")]
        print(f"pool={len(pool)} fetching descriptions for {len(todo)}")
        for i, a in enumerate(todo, 1):
            try:
                meta = parse_article_page(await http.get_text(a["url"]))
                a["excerpt"] = truncate(meta.description, EXCERPT_CHARS) if meta.description else ""
            except Exception as exc:  # keep going; the title alone is still usable
                a["excerpt"] = ""
                a["error"] = type(exc).__name__
            a["fetched"] = True
            if i % 25 == 0:
                POOL.parent.mkdir(parents=True, exist_ok=True)
                POOL.write_text(json.dumps(pool, ensure_ascii=False))
                print(f"  {i}/{len(todo)}")
    for a in pool.values():
        a["publisher"] = PUBLISHER.get(a["source"], a["source"])
    POOL.parent.mkdir(parents=True, exist_ok=True)
    POOL.write_text(json.dumps(pool, ensure_ascii=False))
    print(f"pool={len(pool)} written {POOL} at {datetime.now(UTC).isoformat()}")


if __name__ == "__main__":
    asyncio.run(main())
