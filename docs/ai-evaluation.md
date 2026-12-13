# AI evaluation

Every number below was produced by `backend/eval/run_eval.py` on 2026-12-12. Raw outputs,
including every model summary, are in `backend/eval/results/*.json`. Nothing was
entered by hand.

## Dataset

- **46 real articles** collected on 2026-12-12: 29 Georgian (21 bm.ge, 5 InterPressNews
  KA, 3 Forbes Georgia) and 17 English (InterPressNews EN). Geostat is not in the set,
  because its releases are short tables and fixed-format notices.
- **Only URLs and gold labels are stored** (`eval/dataset.yaml`). The text is fetched
  at evaluation time through the same `HttpClient` as production, and cached locally
  in the git-ignored `eval/.cache/`.
- **Labels were drafted by the AI assistant, then reviewed** against the article lead
  and the publisher's own section. They have not been checked by an independent
  annotator. Sentiment labels are subjective.
- **Accepted alternative categories:** some items carry an `alt` list of other
  categories a human could reasonably accept. For example, a port-investment story
  can be economy or business.

## Metrics

| Metric | Definition |
|---|---|
| Schema valid | Output parses and passes the Pydantic schema (first pass / after the single targeted repair retry) |
| Category strict / lenient | Matches the gold label / matches gold or an accepted alternative |
| Sentiment | 3-class exact match |
| Keyword hit | Share of gold entities found in the predicted keywords (any spelling form) |
| Summary language OK | Summary is written in the article's language |
| Unsupported numbers | Share of summaries containing a number that is not in the source text (a cheap factual-consistency proxy) |
| Latency | Wall time per article, including the repair retry when one happens |

Accuracy metrics are computed over **valid outputs only**. An invalid output is never
stored; production marks it `failed` and retries it in a later run.

## Results

### Embedding classifier (no LLM)

Zero-shot category from cosine similarity to labelled prototypes.

| Embedding model | Strict | Lenient | KA lenient | EN lenient | ms/article | Peak RSS |
|---|---|---|---|---|---|---|
| paraphrase-multilingual-MiniLM-L12-v2 | 50.0% | 76.1% | 79.3% | 70.6% | 15.7 | 865 MB |
| multilingual-e5-small | 41.3% | 52.2% | 51.7% | 52.9% | 18.1 | 1188 MB |

MiniLM is the fallback classifier, used when no LLM is configured.

### LLM (llama.cpp `llama-server`, CPU, Q4_K_M GGUF, JSON-schema output)

| Run | Valid 1st / after retry | Cat. strict | Cat. lenient | Sentiment | Keyword hit | Summary lang OK | Unsupported numbers | p50 / p95 latency |
|---|---|---|---|---|---|---|---|---|
| Qwen3.5-2B, prompt v1 | 100 / 100% | 58.7% | 73.9% | 82.6% | 70.7% | 54.3% | 4.3% | 5.8 / 8.3 s |
| Qwen3.5-2B, prompt v2 | 100 / 100% | 56.5% | 78.3% | 78.3% | 79.3% | 84.8% | 4.3% | 6.8 / 10.2 s |
| Qwen3.5-4B, prompt v2 | 100 / 100%\* | 58.7% | 87.0% | 82.6% | 84.8% | 100% | 2.2% | 21.7 / 33.9 s |
| Qwen3.5-4B, prompt v3, generic repair hint | 93.5 / 95.7% | 68.2% | 90.9% | 81.8% | 88.6% | 100% | 2.3% | 28.7 / 58.9 s† |
| **Qwen3.5-4B, prompt v3, targeted repair hint (production)** | 95.7 / 97.8% | 64.4% | 86.7% | 86.7% | 87.8% | 100% | 2.2% | 17.6 / 37.3 s |

\* The 100% for 4B v2 was measured **before** the truncation validator existed.
Re-validating its stored outputs with the current schema rejects 2 of the 46 (ka07 and
ka16): the Georgian summaries were cut off. The model opened a quotation with „ and
closed it with a straight `"`, which ended the JSON string early. The real validity
was 95.7%, the same as v3. The difference is that v3's failures are caught and retried,
not stored as broken summaries.

† The latency of this run is inflated. The dev servers, Playwright and a report job
were running on the same laptop at the same time. Compare it with the other rows only
loosely.

By language (lenient category / sentiment / keyword hit):

| Run | Georgian | English |
|---|---|---|
| 2B v1 | 65.5 / 82.8 / 58.6 (summary in Georgian only 27.6%) | 88.2 / 82.4 / 91.2 |
| 2B v2 | 72.4 / 75.9 / 72.4 | 88.2 / 82.4 / 91.2 |
| 4B v2 | 86.2 / 82.8 / 77.6 | 88.2 / 82.4 / 97.1 |
| 4B v3 (generic) | 88.9 / 85.2 / 83.3 (n=27 valid) | 94.1 / 76.5 / 97.1 |
| 4B v3 (targeted, production) | 82.1 / 85.7 / 82.1 (n=28 valid) | 94.1 / 88.2 / 97.1 |

## Decisions

- **Production model: Qwen3.5-4B Q4_K_M.**
  - The 2B model wrote half of its Georgian summaries in English under v1. Prompt v2
    fixed most of that (84.8%), but 4B is the only model that always answered in the
    article's language.
  - 4B is also clearly better on category (87–91% vs 74–78% lenient) and on keywords.
  - At about 20 s per article on a 4-vCPU GitHub runner, a 20-minute budget processes
    roughly 50–60 articles per 2-hour run. That is more than the sources publish.
- **The LLM category is primary; the embedding classifier is the fallback.** The LLM
  scores 87–91% lenient against MiniLM's 76%.
- **Prompt v3 is the default.** It adds rules against straight double quotes inside
  Georgian text and requires complete sentences. Together with the schema validator
  and a targeted repair hint, broken summaries are retried rather than published.
- **Sentiment is shown with a label and stays a soft signal.** It is about 80% accurate
  against subjective labels.

## Observed errors

Read from the raw outputs and from a local end-to-end run:

- **Georgian names** are sometimes transliterated wrongly. For example, the report
  overview wrote "Kaka" for Kakha.
- **Counts and numbers** occasionally drift: "five victims" appeared where the source
  was less specific. About 2% of summaries contain a number absent from the source.
- **Category confusions** cluster around economy / business / finance and politics /
  society. The lenient metric exists for exactly these cases.
- **Truncated Georgian summaries** at a „ quotation are now caught (see above). In the
  production configuration, the targeted repair hint fixed 1 of the 2 truncations
  (ka22). The other (ka07) failed twice and would be retried in a later run.
- **Run-to-run variation:** the two v3 runs differ by 4 points in lenient category
  (90.9% vs 86.7%, about 2 items) and 5 points in sentiment. Sampling and retries change
  individual answers, so treat single-run differences under about 5 points as noise.

## Limitations

- **Small set:** 46 items. One item is about 2.2 percentage points, so differences of
  a few points between runs are within noise.
- **No independent annotator:** labels were drafted by the AI assistant and reviewed,
  not double-annotated.
- **Unsupported numbers is a crude proxy.** It does not catch wrong claims that contain
  no numbers.
- **Measured on the developer's machine.** The evaluation ran on an Apple-silicon
  laptop, not on the GitHub runner; production latency is measured by the pipeline
  runs themselves.

## Reproduce

```bash
cd backend
uv sync --extra ai
# start llama-server with the pinned model (see .github/actions/ai-runtime/action.yml)
uv run --extra ai python -m eval.run_eval --llm-url http://127.0.0.1:8088 \
    --llm-label qwen3.5-4b --prompt article_analysis_v3
uv run --extra ai python -m eval.run_eval \
    --embedding sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2
```

# Story Intelligence: grouping articles into stories

Story grouping is **rule-based** (no text generation): each headline + publisher excerpt
is embedded, and an article joins the best open story when

```
score = cos(article, story centroid) + lexical_weight · title-stem overlap
        − time_weight · hours outside the story's span / 72
score ≥ threshold,  cos ≥ cos_floor,  cos(article, story anchor) ≥ anchor_floor,
within 72 h of the story's activity, and the story spans ≤ 7 days.
```

The **anchor** is the story's first article. Comparing every new article with it (not
only with the moving centroid) stops drift: a chain A≈B, B≈C cannot pull C into A's
story when A and C are unrelated. The span limit bounds long-running chains.
`source_count` counts **publishers**: Interpressnews Georgian and English are one.

## Dataset (`backend/eval/stories/events.yaml`)

- 384 real articles from all five sources, 13 Nov – 13 Dec 2026 (mostly 8–13 Dec),
  collected by `eval/stories/mine.py` through `HttpClient`. Only URLs and labels are
  committed; titles and excerpts are read at run time into the git-ignored cache.
- 49 events with 2+ articles (155 articles); the other 229 articles are singletons.
- **Definition:** same story = the main news hook is the same specific occurrence
  (incident, decision, vote, meeting, statement, publication). Follow-ups and reactions
  that refer to that occurrence count; commentary on the same theme does not. Different
  bill readings, different meetings and repeated routine notices (road restrictions,
  outages, exchange rates, Geostat releases) are separate stories.
- Labels were drafted by the AI assistant from candidate pairs (embedding neighbours,
  shared names transliterated across scripts) and reviewed against titles and
  excerpts. Not double-annotated.
- **Split by event, not by article**, so no event contributes to both threshold tuning
  and the result: `test` if `sha256(event id)[0]` is odd, else `tune` (singletons by
  URL). Each split is clustered on its own. Tune: 182 articles, 25 events, 170
  same-story pairs. Test: 202 articles, 24 events, 191 pairs.

## Metrics

Pairwise precision / recall / F1 over all article pairs of a split, also restricted to
**cross-publisher** pairs (what the multi-source view relies on) and **cross-language**
pairs; B-cubed F1 over articles. Thresholds are chosen per configuration by tune F1
(among settings within 0.01 F1 of the best, the strictest drift guards win); the
configuration with the best tune F1 is chosen. Test numbers are only reported.

## Results (`backend/eval/results/stories_clustering.json`)

| Configuration | Tune F1 | Test P | Test R | Test F1 | Cross-publisher P / R | Cross-language F1 | B-cubed F1 |
|---|---|---|---|---|---|---|---|
| MiniLM, title + excerpt (first implementation) | 0.443 | 0.516 | 0.581 | 0.547 | 1.00 / 0.73 | 0.596 | 0.887 |
| MiniLM, title + excerpt, centred | 0.444 | 0.478 | 0.518 | 0.497 | 1.00 / 0.62 | 0.596 | 0.871 |
| e5-small, passage prefix | 0.364 | 0.868 | 0.932 | 0.899 | 0.90 / 1.00 | 0.821 | 0.916 |
| e5-small, query prefix | 0.504 | 0.879 | 0.838 | 0.858 | 0.93 / 1.00 | 0.653 | 0.919 |
| e5-small, passage prefix, centred | 0.531 | 0.712 | 0.738 | 0.725 | 0.91 / 0.84 | 0.727 | 0.867 |
| **e5-small, query prefix, centred (chosen)** | **0.588** | **0.754** | **0.723** | **0.738** | **0.98 / 0.76** | **0.857** | **0.896** |

Chosen settings: `intfloat/multilingual-e5-small`, "query: " prefix on every text
(symmetric similarity), vectors centred per language, threshold 0.375, cos floor 0.30,
anchor floor 0.20, lexical weight 0, time weight 0.10, window 72 h, span 7 days.

**Centring.** Sentence embeddings of one language share a large common component, so
unrelated Georgian headlines score cosine 0.9+ (MiniLM also truncates long Georgian
titles). Subtracting each language's mean vector, estimated without labels from the
last 30 days of stored vectors, spreads the scores and aligns Georgian with English.
The job waits (records `deferred`) until 50 vectors exist rather than cluster with
uncentred scores.

**Reading the table honestly.** Two uncentred e5 settings score higher on *test* than
the chosen one but lower on *tune*: the splits differ in what dominates them (test
pairs are 55% one 15-article event, the Keda collapse; tune pairs are 54% the
Iberia–Crvena Zvezda match, whose articles range from a fan clash to politicians'
statements). Choosing by test would be leakage, so the tune choice stands, and the
spread between rows is a measure of how uncertain these numbers are.

## Limitations

- Small: 49 events, 361 same-story pairs; a few large events dominate pairwise
  metrics. Only 5 events have two or more publishers, because the sources overlap
  little (bm.ge has no paginated archive, so the pool is mostly Interpressnews).
- Cross-language pairs are almost all Interpressnews translating itself: they test
  Georgian–English matching, not cross-publisher agreement.
- Routine series (Geostat releases, road-restriction notices, announcements) look alike
  and are sometimes merged; they are counted as errors.
- Same-speaker statements on one day can merge (a politician's several remarks).

# Story analysis (LLM)

Multi-source analysis runs only for stories with 2+ articles from 2+ publishers, when
the member set changed (fingerprint), up to 4 stories per run within a 300 s budget.
The model returns structured JSON (`story_analysis_v2` since 13 Dec 2026; the results below were measured with v1); then each claim is checked:

1. every sentence or item cites valid source numbers `[n]`;
2. every number in it appears in a cited source (publisher name and time included);
3. Latin-script names appear in a cited Latin-script source;
4. coverage differences and conflicts cite at least two publishers.

A sentence with fewer than 8 letters once citations are removed (a stray `[1, 2]`
left by sentence splitting) is not a claim and is removed as `no_text`.

Ungrounded claims are removed and recorded in `checks.removed`; an overview with no
grounded sentence fails the analysis (retried next run, at most 3 attempts).

## Results (local run, 13 Dec 2026)

`eval/stories/analysis_report.py` summarises what the model actually produced for the
5 multi-publisher stories in the local database (2–14 articles, all from Interpressnews,
Business Media Georgia or Forbes Georgia). Model: Qwen3.5-4B Q4_K_M via llama.cpp, the
same runtime as the scheduled jobs. Output: `eval/results/story_analysis_qwen3.5-4b.json`.

| Language | Valid JSON on 1st attempt | Claims | Removed | Removed by reason | Output in the right language |
|---|---|---|---|---|---|
| English | 5/5 | 54 | 12 (22%) | no citation 6, number 4, name 1, single publisher 1 | 5/5 |
| Georgian | 5/5 | 56 | 15 (27%) | no citation 11, number 2, no text 2 | 5/5 |

How to read it:

- **Every analysis was kept**, but about a quarter of the claims were removed. The most
  common cause is an uncited opening sentence of the overview: the model writes a
  general summary first and cites only the details.
- **Some removals are false alarms.** The number check removed dates such as
  "December 8, 2026" because the sources give the date without the year. The name check
  removed one sentence over the word "Parliament". The checks are deliberately strict:
  losing a correct sentence is cheaper than showing an unsupported one.
- **Real errors it caught:** a casualty count that no single cited source gave
  ("2 dead, 5 injured"), and a "difference" between publishers that cited only one of
  them.
- **What the checks cannot see:** a claim whose numbers and names appear in the cited
  source but whose meaning is wrong. Grounding is checked at the level of citations,
  numbers and names, not meaning. Some kept "differences" are also thin: for the
  500 Global demo day, one is only that the two outlets named the event differently.
- 5 stories is a small sample; the figures describe this run, not a general error rate.

## Prompt v2 for better Georgian (the default)

`story_analysis_v2` adds Georgian style rules aimed at errors seen in v1's output: wrong
subject case („მონაწილეები მოითხოვეს“ instead of „მონაწილეებმა მოითხოვეს“), calques
(„დაკარგული ცხოვრება“ for lives lost, „თანამედროვე ინფორმაციით“ for current
information), „იქნა“ passives and filler openings. `eval/stories/compare_prompts.py`
runs both prompts on the same sources through the same checks and counts these errors
with simple patterns; the outputs were also read side by side.

Three changes in code apply to every prompt:

- truncated publisher excerpts are cut to their last whole sentence before the model
  sees them (it copied fragments such as „კიბერი…“);
- straight quotes in Georgian output become „…“;
- **citation repair**: when sentences come back without `[n]`, the model gets its answer
  back with those sentences listed and is asked to add the supporting source numbers or
  delete them. The repaired answer passes the same checks (a citation added here must
  still contain the claim's numbers and names) and is used only if it keeps more
  grounded claims. One extra call, only when needed; `checks` records it.

Results on the 5 local stories, one sample per prompt and run (Qwen3.5-4B, 13 Dec 2026):

| Run | v1 Georgian kept | v2 Georgian kept | v1 Georgian flags | v2 Georgian flags |
|---|---|---|---|---|
| First v2 draft, no repair | 5/5 | 4/5 | 9 | 8 |
| Shorter v2, no repair | 4/5 | 3/5 | 4 | 0 |
| Shorter v2, with citation repair | 5/5 | 5/5 | 1 | 0 |

With the repair both prompts kept 5/5 English analyses too
(`eval/results/story_prompts_story_analysis_v1_vs_story_analysis_v2_qwen3.5-4b.json`).
The repair was used for 3 of 5 Georgian outputs with v1 and 3 of 5 with v2.

- **v2 writes better Georgian**: correct subject case and plain news sentences, e.g.
  „ქედაში კომერციული ობიექტის სახურავის ჩამონგრევის შედეგად დაიღუპა ორი ადამიანი და
  დაშავდა ხუთი პირი [10].“ Without the repair it lost the largest story twice by
  leaving its overview uncited; with the repair it kept every story.
- **Decision: v2 is the default.**
- **Errors the checks cannot catch remain.** In one v2 analysis the protesters became
  „მოსამართლეებმა“ (judges); the checks verify numbers and Latin-script names, not the
  meaning of Georgian words. Georgian text is AI-generated and labelled as such.
- One sample per prompt: English results varied from 2/5 to 5/5 kept between runs
  before the repair, so small differences are within noise.
