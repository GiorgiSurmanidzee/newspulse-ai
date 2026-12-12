"""Evaluate the AI pipeline on the labelled dataset (eval/dataset.yaml).

    # embeddings / zero-shot classifier only
    uv run python -m eval.run_eval \
        --embedding sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2

    # full pipeline with an LLM served by llama-server (OpenAI-compatible)
    uv run python -m eval.run_eval --llm-url http://127.0.0.1:8088 --llm-label qwen3.5-4b

Metrics (all computed, nothing hand-entered):
- schema validity (first pass and after the single repair retry)
- category accuracy: strict (gold label) and lenient (gold or an accepted alternative)
- sentiment accuracy (3-class)
- keyword hit rate: share of gold entities found in the predicted keywords
- summary checks: language matches the article; no numbers absent from the source
  (a cheap factual-consistency proxy); length in words
- latency p50 / p95 per article
Article text is fetched live and cached only in eval/.cache (git-ignored).
"""

import argparse
import asyncio
import json
import re
import resource
import statistics
import sys
import time
from pathlib import Path

import yaml
from pydantic import ValidationError

from app.ai.classifier import PrototypeClassifier
from app.ai.embeddings import FastEmbedEmbedder
from app.ai.pipeline import LLM_INPUT_CHARS, ArticleAnalyzer
from app.ai.prompts import LANGUAGE_NAMES
from app.ai.providers import OpenAICompatibleProvider, extract_json
from app.ai.schemas import LLMArticleOutput
from app.collectors.base import parse_article_page
from app.collectors.http import HttpClient
from app.collectors.normalize import detect_language
from app.collectors.registry import ALLOWED_HOSTS

EVAL_DIR = Path(__file__).parent
CACHE = EVAL_DIR / ".cache" / "articles.json"
RESULTS = EVAL_DIR / "results"
_NUM = re.compile(r"\d+(?:[.,]\d+)?")


async def load_articles(items: list[dict]) -> dict[str, dict]:
    cache = json.loads(CACHE.read_text()) if CACHE.exists() else {}
    missing = [i for i in items if i["id"] not in cache]
    if missing:
        async with HttpClient(ALLOWED_HOSTS, "NewsPulseAI/1.0 (evaluation)") as http:
            for item in missing:
                meta = parse_article_page(await http.get_text(item["url"]), LLM_INPUT_CHARS)
                cache[item["id"]] = {
                    "title": meta.title or "",
                    "text": meta.lead_text or meta.description or "",
                }
        CACHE.parent.mkdir(exist_ok=True)
        CACHE.write_text(json.dumps(cache, ensure_ascii=False))
    return cache


def keyword_hits(gold: list[str], predicted: list[str]) -> float:
    pred = " | ".join(predicted).casefold()
    return sum(1 for g in gold if g.casefold() in pred) / len(gold)


def unsupported_numbers(summary: str, source: str) -> list[str]:
    src = {n.replace(",", ".") for n in _NUM.findall(source)}
    return [n for n in _NUM.findall(summary) if n.replace(",", ".") not in src and len(n) > 1]


def pct(x: float) -> float:
    return round(100 * x, 1)


def eval_classifier(embedder: FastEmbedEmbedder, items, arts) -> dict:
    clf = PrototypeClassifier(embedder)
    strict = lenient = 0
    t0 = time.perf_counter()
    per_lang: dict[str, list[int]] = {}
    for it in items:
        a = arts[it["id"]]
        emb = embedder.embed_passages([f"{a['title']}. {a['text'][:600]}"])[0]
        label, _ = clf.classify(emb)
        ok = label == it["category"]
        strict += ok
        lenient += ok or label in it.get("alt", [])
        per_lang.setdefault(it["lang"], []).append(int(ok or label in it.get("alt", [])))
    n = len(items)
    return {
        "embedding_model": embedder.model_name,
        "n": n,
        "category_accuracy_strict": pct(strict / n),
        "category_accuracy_lenient": pct(lenient / n),
        "lenient_by_language": {k: pct(sum(v) / len(v)) for k, v in per_lang.items()},
        "ms_per_article": round(1000 * (time.perf_counter() - t0) / n, 1),
        "peak_rss_mb": round(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024 / 1024, 1),
    }


async def eval_llm(
    llm: OpenAICompatibleProvider, embedder, items, arts, limit: int | None, prompt: str
) -> dict:
    analyzer = ArticleAnalyzer(embedder, llm=llm, prompt_name=prompt)
    schema = LLMArticleOutput.model_json_schema()
    rows = []
    for it in items[:limit] if limit else items:
        a = arts[it["id"]]
        lang = detect_language(f"{a['title']} {a['text']}")
        messages = analyzer.prompt.build_messages(
            title=a["title"], text=a["text"][:LLM_INPUT_CHARS], language=LANGUAGE_NAMES[lang]
        )
        t0 = time.perf_counter()
        first_valid, out, err = False, None, None
        try:
            resp = await llm.complete_json(messages, schema, max_tokens=450)
            out = LLMArticleOutput.model_validate(extract_json(resp.content))
            first_valid = True
        except (ValidationError, ValueError) as exc:
            err = str(exc)[:200]
            try:  # same single repair retry as production
                out = await analyzer._llm_analyze(a["title"], a["text"], lang)
            except Exception as exc2:
                err = str(exc2)[:200]
        latency = time.perf_counter() - t0
        row = {
            "id": it["id"],
            "lang": it["lang"],
            "latency_s": round(latency, 2),
            "first_valid": first_valid,
            "valid": out is not None,
            "error": err,
        }
        if out:
            source = f"{a['title']} {a['text']}"
            row.update(
                category=out.category,
                category_ok=out.category == it["category"],
                category_lenient=out.category == it["category"]
                or out.category in it.get("alt", []),
                sentiment=out.sentiment,
                sentiment_ok=out.sentiment == it["sentiment"],
                keyword_hit=keyword_hits(it["keywords"], out.keywords),
                summary_lang_ok=detect_language(out.summary) == it["lang"],
                unsupported_numbers=unsupported_numbers(out.summary, source),
                summary_words=len(out.summary.split()),
                summary=out.summary,
                keywords=out.keywords,
            )
        rows.append(row)
        print(
            f"  {it['id']}: {row.get('category')}/{row.get('sentiment')} "
            f"{latency:.1f}s valid={row['valid']}",
            file=sys.stderr,
        )

    valid = [r for r in rows if r["valid"]]
    n = len(rows)
    lat = sorted(r["latency_s"] for r in rows)

    def mean(key: str, subset=valid) -> float:
        return pct(sum(float(r[key]) for r in subset) / len(subset)) if subset else 0.0

    by_lang = {}
    for lang in ("ka", "en"):
        sub = [r for r in valid if r["lang"] == lang]
        if sub:
            by_lang[lang] = {
                "n": len(sub),
                "category_lenient": mean("category_lenient", sub),
                "sentiment": mean("sentiment_ok", sub),
                "keyword_hit": mean("keyword_hit", sub),
                "summary_language_ok": mean("summary_lang_ok", sub),
            }
    return {
        "model": llm.model_name,
        "n": n,
        "schema_valid_first_pass": pct(sum(r["first_valid"] for r in rows) / n),
        "schema_valid_after_retry": pct(len(valid) / n),
        "category_accuracy_strict": mean("category_ok"),
        "category_accuracy_lenient": mean("category_lenient"),
        "sentiment_accuracy": mean("sentiment_ok"),
        "keyword_hit_rate": mean("keyword_hit"),
        "summary_language_ok": mean("summary_lang_ok"),
        "summaries_with_unsupported_numbers": pct(
            sum(1 for r in valid if r["unsupported_numbers"]) / len(valid)
        )
        if valid
        else 0.0,
        "avg_summary_words": round(statistics.mean(r["summary_words"] for r in valid), 1)
        if valid
        else 0,
        "latency_p50_s": round(statistics.median(lat), 2),
        "latency_p95_s": round(lat[min(n - 1, int(0.95 * n))], 2),
        "by_language": by_lang,
        "rows": rows,
    }


async def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument(
        "--embedding", default="sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2"
    )
    p.add_argument("--llm-url")
    p.add_argument("--llm-label", default="llm")
    p.add_argument("--limit", type=int)
    p.add_argument("--prompt", default="article_analysis_v3")
    args = p.parse_args()

    items = yaml.safe_load((EVAL_DIR / "dataset.yaml").read_text(encoding="utf-8"))["items"]
    arts = await load_articles(items)
    embedder = FastEmbedEmbedder(args.embedding)
    RESULTS.mkdir(exist_ok=True)

    if not args.llm_url:
        result = eval_classifier(embedder, items, arts)
        name = f"classifier_{args.embedding.split('/')[-1]}"
    else:
        llm = OpenAICompatibleProvider(args.llm_url, args.llm_label, timeout=600)
        result = await eval_llm(llm, embedder, items, arts, args.limit, args.prompt)
        await llm.aclose()
        name = f"llm_{args.llm_label}_{args.prompt}"
        result["prompt"] = args.prompt
    (RESULTS / f"{name}.json").write_text(json.dumps(result, ensure_ascii=False, indent=2))
    print(
        json.dumps({k: v for k, v in result.items() if k != "rows"}, ensure_ascii=False, indent=2)
    )


if __name__ == "__main__":
    asyncio.run(main())
