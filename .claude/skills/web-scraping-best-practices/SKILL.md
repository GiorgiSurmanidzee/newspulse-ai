---
name: web-scraping-best-practices
description: Practical rules for maintainable, reliable, efficient and responsible Python web scraping in NewsPulse AI. Use whenever you add, change or review a collector (backend/app/collectors), the shared HttpClient, the collection service, parser fixtures/tests, or source compliance notes. Also part of the code-review criteria for any change under backend/app/collectors or backend/app/services/collection.py.
allowed-tools: Read, Write, Edit, Glob, Grep, Bash
---

# Web scraping best practices (NewsPulse AI)

Zero-cost, standard-library-first scraping: `httpx` (async), `feedparser`, `BeautifulSoup` + `lxml`,
`tenacity`, `urllib.robotparser`. **No external scraping APIs, headless browsers, proxies or
CAPTCHA services.** If a page needs JavaScript or an anti-bot challenge to load, the source is out of scope.

## 1. Compliance first (before writing any code)

1. Read `robots.txt` for the exact paths you will request. A generic `User-agent: *  Disallow: /` excludes the source.
2. Read the site's terms, about, copyright and "use of materials" pages. Record in `docs/sources.md` and in the
   `SourceSpec.terms_note` in `app/collectors/registry.py`:
   - a quote or paraphrase of the relevant clause, and the date it was checked
   - `display_excerpt`: `True` only when reuse or quotation is explicitly permitted
3. Never bypass authentication, paywalls, rate limits, bot challenges or geo-blocks. Never rotate
   user agents or IPs to look like someone else.
4. Store **metadata + at most a 300-character publisher excerpt + our own summary + the link**.
   Lead text (≤1,500 chars) may be used **in memory only**, for analysis. Never persist or display full article bodies.
5. Identify honestly: `User-Agent: NewsPulseAI/1.0 (+repo URL)`.

## 2. Choose the cheapest reliable discovery method

Use the first of these the source offers:

1. Official **RSS/Atom** feed (`feedparser.parse(bytes)`): read `title`, `link`, `published`, `tags` and `summary`. Ignore `content:encoded`.
2. **Listing page** HTML: one request returns the newest N items with title, URL and date.
3. **News sitemap** (`<news:news>`): only when it's small. Check its size first, because some are tens of MB. Prefer the newest child sitemap.
4. **Article page** detail fetch: only for **new** URLs, after de-duplication.

Get metadata from structured data before falling back to visual HTML, in this order:
JSON-LD `NewsArticle` (`headline`, `datePublished`, `articleSection`, `keywords`, `description`)
→ OpenGraph / `article:*` meta tags → semantic HTML (`<time datetime>`, `<article>`, `<h1>`) → CSS classes.
CSS-module class names such as `Foo-module__ibUNnG__title` are build artifacts. Match on stable parts
instead: `a[href^="/en/article/"] h3`, `time[datetime]`, `div.news-item`.

## 3. HTTP: async, bounded, polite

Every request goes through `app.collectors.http.HttpClient`. Never create ad-hoc `httpx` clients in a collector.

- **Timeouts** on every request (`httpx.Timeout`, default 20 s). No request may hang a job.
- **Retries:** bounded (3 attempts), exponential backoff with jitter (`wait_exponential_jitter`). Retry only
  transport errors and 429/5xx, never 4xx (except 429).
- **Rate limiting:** a per-host minimum interval (≥1 s) enforced with an `asyncio.Lock`, plus a global
  `asyncio.Semaphore` capping concurrency.
- **Concurrency:** sources run in parallel. Requests to the same host are serialized by the throttle.
- **robots.txt:** fetched once per host and cached for the process. A 401/403 on robots.txt means disallow all.
- **Host allowlist (SSRF guard):** only hosts declared in `SourceSpec.collector.hosts`, re-checked after
  redirects. No endpoint ever fetches a user-supplied URL.
- **Response limits:** reject non-HTML/XML content types and bodies over a size cap (5 MB) before parsing.
- Reuse one `AsyncClient` per job (connection pooling) and close it with `async with`.

## 4. Parsing: pure, defensive, testable

- Each source has a **pure** function `parse_<source>_listing(html|bytes) -> list[DiscoveredItem]`. It does no I/O, so it can be tested offline.
- Collector classes only orchestrate: `discover()` = fetch + parse.
- Missing fields degrade gracefully: skip a card with no URL or title, and fall back to page metadata for the date. Never crash the whole listing because one card is malformed.
- Normalize everything in `app/collectors/normalize.py`:
  - `clean_text` (strip tags, unescape entities, NFC, collapse whitespace)
  - `canonicalize_url` (https, lowercase host without `www.`, drop fragment and tracking params, sort the query, strip the trailing slash)
  - `parse_datetime`: ISO-8601, RFC-822, and the Georgian/English formats our sources use. Naive local times are assumed to be **Asia/Tbilisi (UTC+4)**, and everything is stored in **UTC**.
  - `detect_language` (script ratio; this is rule-based, never call it AI)
- `truncate()` cuts at a word boundary and adds "…". Excerpts are capped at 300 chars.

## 5. Incremental collection and de-duplication

1. Discover the newest N items (`MAX_ITEMS_PER_SOURCE`, 25 by default).
2. Canonicalize the URLs and query the existing `canonical_url`s in **one** `IN (...)` query.
3. Fetch details **only for unseen URLs**. A repeat run costs one request per source.
4. Insert with `INSERT ... ON CONFLICT DO NOTHING RETURNING id` on the unique `canonical_url` **and**
   `content_hash` (SHA-256 of normalized title + publication day + first 200 chars of text). This catches
   re-published stories under new URLs without merging daily recurring titles.
5. Wrap each insert in a SAVEPOINT (`session.begin_nested()`), so one bad row can't roll back the batch.

## 6. Error handling and isolation

- Sources run via `asyncio.gather(..., return_exceptions=True)`, so one failing source can never cancel the others.
- Errors are recorded per stage (`discover | detail | insert | analyze`) with the source and URL in `collection_errors`.
  Messages are truncated and never contain secrets.
- Per-source status is `ok | partial | failed`. The run is `success | partial | failed`, written to `collection_runs` and shown on the Automation Logs page.
- A run that never finishes (killed runner) is closed as `failed` by the next job (`mark_interrupted_runs`).

## 7. Structured logging

Use `structlog` JSON events with stable names (`collector.finished`, `run.error`, `processing.claimed`) and keyword
fields (`source=`, `url=`, `inserted=`). Never log full page bodies, lead text, cookies, or connection strings.

## 8. Automated parser testing

- Fixtures in `backend/tests/fixtures/` are **minimal synthetic HTML/XML that reproduce the real markup
  structure** (tags, attributes, date formats). Never commit copies of real articles.
- Every parser needs tests for: the happy path, missing fields, duplicate cards, date formats (including
  Tbilisi-local and RFC-822), and Georgian text.
- Mock HTTP with `respx` or `httpx.MockTransport`. Unit tests never hit the network. Live smoke tests are
  opt-in (`-m live`).
- Test the `HttpClient` contracts: allowlist, robots disallow, retry on 503, no retry on 404, throttling.
- When a site changes its markup: update the fixture to the new structure first (a failing test), then the parser.

## 9. Adding a new source (checklist)

1. Compliance research recorded in `docs/sources.md` and `registry.py` (§1).
2. Pick the discovery method (§2), and write the pure parser plus fixture tests.
3. Subclass `BaseCollector`: set `slug`, `hosts`, `fetch_pages`, and implement `discover()`.
4. Add a `SourceSpec` (with `display_excerpt` from the terms). The seed job upserts it on the next run.
5. Run `uv run python -m app.jobs.collect --max-items 5` locally, check the logs, then re-run to confirm 0 inserts and N duplicates.

## 10. Code-review criteria for collector changes

Reject or fix if any of these is true:

- [ ] Requests bypass `HttpClient` (no timeout, retry, throttle, robots check or allowlist).
- [ ] Retries are unbounded, retry on 4xx, or there's no backoff.
- [ ] A parser does I/O, or crashes on a missing field instead of skipping the item.
- [ ] Timestamps are naive or not converted to UTC, or URLs are compared without `canonicalize_url`.
- [ ] Detail pages are fetched before de-duplication, or there's an N+1 existence query.
- [ ] Full article text is stored, logged or returned by the API, or an excerpt is shown where `display_excerpt` is false.
- [ ] One source's failure can propagate to the others, or errors aren't written to `collection_errors`.
- [ ] A new source lacks compliance notes, fixtures, or tests.
- [ ] A new paid service, scraping API, browser automation or heavy dependency was added.
