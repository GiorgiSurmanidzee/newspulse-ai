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
