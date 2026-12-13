"""Story clustering evaluation: choose thresholds on the tune events, report on test.

    uv run --extra ai python -m eval.stories.run_story_eval [--quick]

Input: eval/stories/events.yaml (URLs + gold events + split) and the title/excerpt
pool in eval/.cache/story_pool.json (built by eval.stories.mine; any URL missing from
it is fetched through HttpClient). Each split is clustered on its own with the
production StoryClusterer, articles in publication order, so no tuning signal
crosses into the test result.

Metrics, per split:
- pairwise precision / recall / F1 over all article pairs of the split, plus the
  same restricted to cross-publisher pairs and to cross-language pairs;
- B-cubed precision / recall / F1 over articles.

Embedding configurations compared: model x text (title + excerpt, or title only) x
e5 prefix ("passage: " as production uses for documents, or the symmetric "query: ")
x centring (subtracting each language's mean vector, computed from the split itself
without labels, which removes the large component shared by all texts of a language).
Thresholds are chosen per configuration by pairwise F1 on tune (among settings
within 0.01 F1 of the best, the strictest drift guards win); the configuration with
the best tune F1 is chosen. The test split is only reported.
Results: eval/results/stories_clustering.json.
"""

import argparse
import asyncio
import hashlib
import itertools
import json
from collections import defaultdict
from datetime import UTC, datetime

import numpy as np
import yaml

from app.ai.embeddings import get_embedder
from app.collectors.base import EXCERPT_CHARS, parse_article_page
from app.collectors.http import HttpClient
from app.collectors.normalize import truncate
from app.collectors.registry import ALLOWED_HOSTS
from app.services.stories import (
    Centering,
    ClusterParams,
    Item,
    StoryClusterer,
    embedding_text,
    title_stems,
)
from eval.run_eval import EVAL_DIR, RESULTS
from eval.stories.mine import POOL, PUBLISHER

MODELS = {
    "minilm": "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2",
    "e5": "intfloat/multilingual-e5-small",
}
LANG = {"ipn_en": "en", "geostat_en": "en"}  # every other configured source is Georgian


def split_of(key: str) -> str:
    return "test" if hashlib.sha256(key.encode()).digest()[0] % 2 else "tune"


async def load_pool(urls: list[str]) -> dict[str, dict]:
    pool: dict[str, dict] = json.loads(POOL.read_text()) if POOL.exists() else {}
    missing = [u for u in urls if u not in pool]
    if missing:
        print(f"fetching {len(missing)} articles missing from {POOL}")
        async with HttpClient(ALLOWED_HOSTS, "NewsPulseAI/1.0 (evaluation)") as http:
            for url in missing:
                meta = parse_article_page(await http.get_text(url))
                if not meta.published_at:
                    raise SystemExit(f"no publication time on {url}")
                source = next(
                    (s for s, host in PUBLISHER.items() if host in url and s != "ipn_en"),
                    "unknown",
                )
                if "interpressnews.ge/en/" in url:
                    source = "ipn_en"
                pool[url] = {
                    "url": url,
                    "title": meta.title or "",
                    "excerpt": truncate(meta.description or "", EXCERPT_CHARS),
                    "published_at": meta.published_at.astimezone(UTC).isoformat(),
                    "source": source,
                    "publisher": PUBLISHER.get(source, source),
                }
        POOL.parent.mkdir(parents=True, exist_ok=True)
        POOL.write_text(json.dumps(pool, ensure_ascii=False))
    return pool


def load_dataset() -> list[dict]:
    data = yaml.safe_load((EVAL_DIR / "stories" / "events.yaml").read_text(encoding="utf-8"))
    splits: dict[str, str] = data["events"]
    rows = []
    for n, a in enumerate(data["articles"]):
        event = a.get("event")
        if event is not None and event not in splits:
            raise SystemExit(f"unknown event {event!r}")
        gold = event or f"single:{n}"
        split = splits[event] if event else split_of(a["url"])
        rows.append({"url": a["url"], "gold": gold, "split": split})
    return rows


def embed(model: str, prefix: str, texts: list[str]) -> np.ndarray:
    e = get_embedder(MODELS[model])
    vectors = e.embed_queries(texts) if prefix == "query" else e.embed_passages(texts)
    return np.asarray(vectors, dtype=np.float32)


def center(arts: list[dict], vectors: np.ndarray) -> np.ndarray:
    """Production centring (Centering), fitted on the split itself without labels,
    as the job fits it on the recent articles it clusters."""
    c = Centering.fit(((a["lang"], v) for a, v in zip(arts, vectors, strict=True)), 50)
    assert c is not None
    return np.stack([c.apply(v, a["lang"]) for a, v in zip(arts, vectors, strict=True)])


def cluster(arts: list[dict], vectors: np.ndarray, p: ClusterParams) -> list[int]:
    """Assign a predicted story index to each article (input in publication order)."""
    c = StoryClusterer(p)
    ids: dict[int, int] = {}
    for k, a in enumerate(arts):
        story, _ = c.add(Item(k, vectors[k], a["stems"], a["publisher"], a["published_at"]))
        ids.setdefault(id(story), len(ids))
        a_story = ids[id(story)]
        arts[k]["_pred"] = a_story
    return [a["_pred"] for a in arts]


def prf(tp: int, fp: int, fn: int) -> dict:
    p = tp / (tp + fp) if tp + fp else 1.0
    r = tp / (tp + fn) if tp + fn else 1.0
    f = 2 * p * r / (p + r) if p + r else 0.0
    return {
        "precision": round(p, 3),
        "recall": round(r, 3),
        "f1": round(f, 3),
        "tp": tp,
        "fp": fp,
        "fn": fn,
    }


def metrics(arts: list[dict], pred: list[int]) -> dict:
    counts = {k: [0, 0, 0] for k in ("all", "cross_publisher", "cross_language")}
    for i, j in itertools.combinations(range(len(arts)), 2):
        same_gold = arts[i]["gold"] == arts[j]["gold"]
        same_pred = pred[i] == pred[j]
        if not (same_gold or same_pred):
            continue
        idx = 0 if same_gold and same_pred else (1 if same_pred else 2)
        keys = ["all"]
        if arts[i]["publisher"] != arts[j]["publisher"]:
            keys.append("cross_publisher")
        if arts[i]["lang"] != arts[j]["lang"]:
            keys.append("cross_language")
        for k in keys:
            counts[k][idx] += 1
    out = {k: prf(*v) for k, v in counts.items()}
    # B-cubed over articles.
    gold_sets, pred_sets = defaultdict(set), defaultdict(set)
    for k, a in enumerate(arts):
        gold_sets[a["gold"]].add(k)
        pred_sets[pred[k]].add(k)
    bp = br = 0.0
    for k, a in enumerate(arts):
        g, s = gold_sets[a["gold"]], pred_sets[pred[k]]
        both = len(g & s)
        bp += both / len(s)
        br += both / len(g)
    n = len(arts)
    bp, br = bp / n, br / n
    out["bcubed"] = {
        "precision": round(bp, 3),
        "recall": round(br, 3),
        "f1": round(2 * bp * br / (bp + br), 3) if bp + br else 0.0,
    }
    return out


def grid(quick: bool, model: str, centered: bool):
    if centered:  # centred cosines spread over roughly -0.2..1
        lo, hi, floors, anchors = 0.2, 1.0, (0.1, 0.2, 0.3, 0.4), (0.0, 0.1, 0.2, 0.3)
    elif model == "e5":  # e5 compresses cosines into roughly 0.7..1
        lo, hi, floors, anchors = 0.5, 1.2, (0.5, 0.7, 0.8), (0.0, 0.6, 0.75)
    else:
        lo, hi, floors, anchors = 0.4, 1.1, (0.3, 0.4, 0.5, 0.6), (0.0, 0.3, 0.45)
    steps = np.arange(lo, hi + 1e-9, 0.1 if quick else 0.025)
    lexical = (0.0, 0.4) if quick else (0.0, 0.2, 0.4, 0.6, 0.8)
    for t, cf, af, lw in itertools.product(steps, floors, anchors, lexical):
        yield ClusterParams(
            threshold=round(float(t), 3), cos_floor=cf, anchor_floor=af, lexical_weight=lw
        )


TOLERANCE = 0.01


def select(tried: list[tuple[ClusterParams, dict]]) -> tuple[ClusterParams, dict]:
    """Best pairwise F1 on tune; among settings within TOLERANCE of it, the strictest
    drift guards win (anchor floor, then cosine floor), then precision."""
    best = max(m["all"]["f1"] for _, m in tried)
    near = [(p, m) for p, m in tried if m["all"]["f1"] >= best - TOLERANCE]
    return max(
        near, key=lambda pm: (pm[0].anchor_floor, pm[0].cos_floor, pm[1]["all"]["precision"])
    )


def errors(arts: list[dict], pred: list[int], limit: int = 15) -> dict:
    """URLs of wrongly merged and missed pairs (test split), for the write-up."""
    merged, missed = [], []
    for i, j in itertools.combinations(range(len(arts)), 2):
        sg, sp = arts[i]["gold"] == arts[j]["gold"], pred[i] == pred[j]
        if sp and not sg:
            merged.append([arts[i]["url"], arts[j]["url"]])
        elif sg and not sp:
            missed.append([arts[i]["url"], arts[j]["url"]])
    return {
        "merged": merged[:limit],
        "missed": missed[:limit],
        "merged_total": len(merged),
        "missed_total": len(missed),
    }


async def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--quick", action="store_true", help="coarse grid (smoke test)")
    args = ap.parse_args()

    rows = load_dataset()
    pool = await load_pool([r["url"] for r in rows])
    for r in rows:
        a = pool[r["url"]]
        r.update(
            title=a["title"],
            excerpt=a.get("excerpt") or "",
            publisher=a["publisher"],
            lang=LANG.get(a["source"], "ka"),
            published_at=datetime.fromisoformat(a["published_at"]),
            stems=title_stems(a["title"]),
        )
    rows.sort(key=lambda r: (r["published_at"], r["url"]))
    by_split = {s: [r for r in rows if r["split"] == s] for s in ("tune", "test")}

    def describe(arts: list[dict]) -> dict:
        golds = defaultdict(list)
        for a in arts:
            golds[a["gold"]].append(a)
        multi = [g for g in golds.values() if len(g) > 1]
        return {
            "articles": len(arts),
            "events_with_2plus_articles": len(multi),
            "multi_publisher_events": sum(len({a["publisher"] for a in g}) > 1 for g in multi),
            "cross_language_events": sum(len({a["lang"] for a in g}) > 1 for g in multi),
            "same_story_pairs": sum(len(g) * (len(g) - 1) // 2 for g in multi),
        }

    configs = [
        (model, text, prefix, centered)
        for model, text, prefix in [
            ("minilm", "title+excerpt", "passage"),
            ("minilm", "title", "passage"),
            ("e5", "title+excerpt", "passage"),
            ("e5", "title+excerpt", "query"),
            ("e5", "title", "query"),
        ]
        for centered in (False, True)
    ]
    results = []
    for model, text, prefix, centered in configs:
        name = (
            f"{model}/{text}"
            + (f"/{prefix}" if model == "e5" else "")
            + ("/centered" if centered else "")
        )
        texts = {
            s: [
                embedding_text(a["title"], a["excerpt"]) if text == "title+excerpt" else a["title"]
                for a in arts
            ]
            for s, arts in by_split.items()
        }
        vecs = {s: embed(model, prefix, t) for s, t in texts.items()}
        if centered:
            vecs = {s: center(by_split[s], v) for s, v in vecs.items()}
        tried = [
            (p, metrics(by_split["tune"], cluster(by_split["tune"], vecs["tune"], p)))
            for p in grid(args.quick, model, centered)
        ]
        p, tune_m = select(tried)
        test_pred = cluster(by_split["test"], vecs["test"], p)
        test_m = metrics(by_split["test"], test_pred)
        print(
            f"{name:30} tune F1={tune_m['all']['f1']:.3f}  test P={test_m['all']['precision']:.3f}"
            f" R={test_m['all']['recall']:.3f} F1={test_m['all']['f1']:.3f}"
            f"  xpub F1={test_m['cross_publisher']['f1']:.3f}"
            f"  xlang F1={test_m['cross_language']['f1']:.3f}  {p}"
        )
        results.append(
            {
                "config": name,
                "model": MODELS[model],
                "text": text,
                "prefix": prefix if model == "e5" else None,
                "centered_by_language": centered,
                "params": {
                    k: getattr(p, k)
                    for k in (
                        "threshold",
                        "cos_floor",
                        "anchor_floor",
                        "lexical_weight",
                        "time_weight",
                        "window_hours",
                        "max_span_hours",
                    )
                },
                "tune": tune_m,
                "test": test_m,
                "test_errors": errors(by_split["test"], test_pred),
            }
        )

    chosen = max(results, key=lambda r: (r["tune"]["all"]["f1"], r["tune"]["all"]["precision"]))
    out = {
        "generated_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "dataset": {s: describe(a) for s, a in by_split.items()},
        "selection": (
            "per configuration: best pairwise F1 on the tune split, preferring the strictest "
            f"drift guards among settings within {TOLERANCE} F1 of it; configuration: best tune F1"
        ),
        "grid": "quick" if args.quick else "full",
        "chosen": chosen["config"],
        "results": results,
    }
    RESULTS.mkdir(exist_ok=True)
    path = RESULTS / ("stories_clustering_quick.json" if args.quick else "stories_clustering.json")
    path.write_text(json.dumps(out, ensure_ascii=False, indent=2))
    print(f"chosen: {chosen['config']}  written {path}")


if __name__ == "__main__":
    asyncio.run(main())
