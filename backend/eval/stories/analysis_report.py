"""Story-analysis evaluation: what the model produced and what the checks removed.

    uv run python -m eval.stories.analysis_report --label qwen3.5-4b

Reads every story analysis in DATABASE_URL (run `python -m app.jobs.stories` with an
LLM first) and reports, per language: schema-valid output and on which attempt, claims
generated, claims removed by each grounding check, and whether the text is in the
requested language. Writes eval/results/story_analysis_<label>.json.
"""

import argparse
import asyncio
import json
import re
from collections import Counter
from datetime import UTC, datetime

from sqlalchemy import select

from app.core.database import write_sessionmaker
from app.models import Story, StoryAnalysis
from eval.run_eval import RESULTS

_KA = re.compile(r"[Ⴀ-ჿ]")
_LATIN = re.compile(r"[A-Za-z]")


def in_language(text: str, lang: str) -> bool:
    ka, latin = len(_KA.findall(text)), len(_LATIN.findall(text))
    if ka + latin == 0:
        return False
    share = ka / (ka + latin)
    return share >= 0.7 if lang == "ka" else share <= 0.1


async def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--label", required=True)
    args = ap.parse_args()
    async with write_sessionmaker()() as s:
        rows = (await s.execute(select(StoryAnalysis, Story).join(Story))).all()
    per_lang: dict[str, Counter] = {}
    reasons: dict[str, Counter] = {}
    stories = []
    for a, story in rows:
        stories.append(
            {
                "story_id": story.id,
                "status": a.status,
                "articles": a.article_count,
                "publishers": story.source_count,
                "languages": sorted(a.payload or {}),
            }
        )
        for lang, c in (a.checks or {}).items():
            if not isinstance(c, dict):
                continue
            n = per_lang.setdefault(lang, Counter())
            n["outputs"] += 1
            n[f"attempts_{c.get('attempts', 1)}"] += 1
            n["claims"] += c.get("claims", 0)
            dropped = sum(c.get("dropped", {}).values())
            n["claims_removed"] += dropped
            reasons.setdefault(lang, Counter()).update(c.get("dropped", {}))
            content = (a.payload or {}).get(lang)
            if content:
                n["kept"] += 1
                n["language_match"] += in_language(content["overview"], lang)
            elif c.get("overview") == "ungrounded":
                n["overview_ungrounded"] += 1
            else:
                n["invalid_after_retry"] += 1
    summary = {
        lang: {
            **dict(n),
            "removed_share": round(n["claims_removed"] / n["claims"], 3) if n["claims"] else None,
            "removed_by_reason": dict(reasons.get(lang, {})),
        }
        for lang, n in per_lang.items()
    }
    out = {
        "generated_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "model": args.label,
        "stories": stories,
        "by_language": summary,
    }
    RESULTS.mkdir(exist_ok=True)
    path = RESULTS / f"story_analysis_{args.label}.json"
    path.write_text(json.dumps(out, ensure_ascii=False, indent=2))
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    print(f"written {path}")


if __name__ == "__main__":
    asyncio.run(main())
