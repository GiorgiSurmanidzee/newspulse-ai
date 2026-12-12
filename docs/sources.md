# Sources and compliance

The source catalogue in code is [`backend/app/collectors/registry.py`](../backend/app/collectors/registry.py).
This page records why each source is included, how it is collected, and what we
show. Checks were made on **12 December 2026**.

## Collection rules (all sources)

- **Only public pages:** we never log in, never get around paywalls or anti-bot
  challenges, and never use region or age workarounds.
- **robots.txt is checked** before every host is fetched. A `Disallow` (or a 401/403
  on robots.txt) blocks the fetch.
- **Identified bot:** `User-Agent: NewsPulseAI/1.0 (+https://github.com/GiorgiSurmanidzee/newspulse-ai; media monitoring)`.
- **Polite pacing:** at most 1 request per second per host and 6 concurrent requests
  in total. Only new URLs get a detail fetch: deduplication runs first.
- **Nothing is republished.** The database stores:
  - title, URL, publication date and detected language;
  - a publisher excerpt of at most 300 characters (only *shown* where the terms
    permit it);
  - our own AI summary, keywords and category.

  Article text (the first ~1,500 characters) is read **in memory only** for the AI
  step and is never stored.
- **Every article links to the original publisher** and names it.
- **Any source can be switched off** with its `enabled` flag if a publisher objects.

## Included sources

| Source | How we collect | robots.txt | Terms of use | Excerpt shown? |
|---|---|---|---|---|
| **Business Media Georgia** (bm.ge), Georgian | Public listing page `/category/all`, then the article page for new items only. The 23 MB sitemap was rejected as too heavy. | `Allow: /` (except /admin, /news/search) | No public reuse terms found ([about page](https://bm.ge/about)). We treat all rights as reserved. | **No.** Headline, our summary and a link. |
| **Interpressnews** (Georgian and English editions) | Public "latest news" listing pages, then the article page for new items only | Allows crawling | [Terms](https://www.interpressnews.ge/en/article/234526-masalis-gamokenebis-pirobebi): material is IPN's intellectual property; republishing needs a written agreement (a fee applies otherwise). | **No.** We don't republish: headline, our summary and a link. |
| **Geostat**, National Statistics Office (English) | Public news listing `/en/news`. No detail fetch, because releases are PDF/ZIP. | Empty `Disallow` (everything allowed) | [Terms of use](https://geostat.ge/en/page/monacemta-gamoyenebis-pirobebi) allow downloading, copying and sharing data for any purpose, with attribution. | **Yes**, with attribution to Geostat. |
| **Forbes Georgia** (forbes.ge), Georgian | Official WordPress RSS feed (`/feed/`). We use only the item `description`, never `content:encoded`. | Empty `Disallow` | The site footer says "All Rights Reserved"; there is no excerpt licence. | **No.** Headline, our summary and a link. |

## Considered and excluded

| Source | Reason |
|---|---|
| netgazeti.ge | Serves an automated bot-challenge page. Getting around it would break our rule against bypassing anti-bot protections. |
| civil.ge | `robots.txt`: `User-agent: * / Disallow: /` |

## Why showing our own summary is acceptable

The summary is a short text written by our model. It states the reported facts in
new words and always links to the source. It is not a copy, translation or
substitute for the article. For sources whose terms don't permit excerpts, the
publisher's own text never appears in the UI.

## Adding a source

Follow the checklist in
[`.claude/skills/web-scraping-best-practices/SKILL.md`](../.claude/skills/web-scraping-best-practices/SKILL.md),
section 10. Add a row to this page, with the date you checked it, before enabling
the source.
