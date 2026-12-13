"""Compare two story-analysis prompt versions on the same stories and sources.

    LLM_BASE_URL=http://127.0.0.1:8088 uv run python -m eval.stories.compare_prompts \
        --a story_analysis_v1 --b story_analysis_v2 --label qwen3.5-4b

For every story in DATABASE_URL with 2+ articles from 2+ publishers, both prompts get
the identical numbered sources and run through the production `generate()` and
`ground()`. Nothing is written to the database. Reported per prompt and language:
valid output and attempts, claims removed by each grounding check, and rule-based
Georgian style flags counted in the text that survived grounding (known calques,
straight quotes, unbalanced „“, numbers in parentheses, copied cut-off text,
overlong latest development). The grounded outputs are saved side by side for a
human read; the flags are a proxy, not a fluency score.

Writes eval/results/story_prompts_<a>_vs_<b>_<label>.json.
"""

import argparse
import asyncio
import json
import re
from collections import Counter
from datetime import UTC, datetime

from sqlalchemy import select

from app.ai.prompts import load_prompt
from app.ai.providers import LLMError
from app.core.config import get_settings
from app.core.database import write_sessionmaker
from app.jobs.common import make_llm
from app.models import Story
from app.services.story_analysis import (
    LANGUAGES,
    analyse_language,
    select_sources,
    source_text,
    split_sentences,
    story_members,
)
from eval.run_eval import RESULTS

# Calques and filler seen in v1's Georgian output (see story_analysis_v2.yaml).
CALQUES = {
    "lives_lost": re.compile(r"დაკარგულ\w* ცხოვრ"),
    "current_information": re.compile(r"თანამედროვე ინფორმაცი"),
    "iqna_passive": re.compile(r"\bიქნა\b"),
    "event_happened_opening": re.compile(r"მოვლენა მოხდა"),
    "noteworthy_filler": re.compile(r"აღსანიშნავია"),
    "moiqvana_for_reported": re.compile(r"მოიყვან"),
}
_CITES = re.compile(r"\[[\d,\s]+\]")


def texts(payload: dict) -> list[tuple[str, str]]:
    """(field, text) for every generated sentence-bearing field, citations kept."""
    out: list[tuple[str, str]] = []
    for field in ("overview", "latest_development"):
        if payload.get(field):
            out.append((field, payload[field]))
    for field in ("key_developments", "key_facts", "uncertain"):
        out += [(field, t) for t in payload.get(field) or []]
    for field in ("coverage_differences", "conflicts"):
        out += [(field, d.get("detail", "")) for d in payload.get(field) or []]
    return out


def style_flags(payload: dict, lang: str) -> Counter:
    flags: Counter = Counter()
    for field, text in texts(payload):
        plain = _CITES.sub("", text)
        if "…" in plain or "..." in plain:
            flags["copied_cut_off_text"] += 1
        if re.search(r"\(\s*\d+(?:\s*,\s*\d+)+\s*\)", plain):
            flags["numbers_in_parentheses"] += 1
        if field == "latest_development" and (
            len(plain.split()) > 30 or len(split_sentences(text)) > 1
        ):
            flags["latest_not_one_short_sentence"] += 1
        if lang == "ka":
            if '"' in plain:
                flags["straight_quotes"] += 1
            if plain.count("„") != plain.count("“"):
                flags["unbalanced_quotes"] += 1
            for name, rx in CALQUES.items():
                if rx.search(plain):
                    flags[name] += 1
    return flags


async def run_prompt(llm, prompt: str, sources: list[dict], by_n: dict) -> dict:
    result: dict = {}
    for code, language in LANGUAGES.items():
        try:
            grounded, check = await analyse_language(llm, sources, by_n, language, code, prompt)
        except (LLMError, ValueError) as exc:
            result[code] = {"error": f"{type(exc).__name__}: {exc}"[:300]}
            continue
        result[code] = {
            "attempts": check["attempts"],
            "citation_repair": check.get("citation_repair"),
            "claims": check.get("claims", 0),
            "dropped": check["dropped"],
            "removed": check["removed"],
            "grounded": grounded,
            "style_flags": dict(style_flags(grounded or {}, code)),
        }
    return result


def summarise(stories: list[dict], key: str) -> dict:
    summary = {}
    for code in LANGUAGES:
        runs = [s[key][code] for s in stories if code in s[key]]
        ok = [r for r in runs if "error" not in r]
        claims = sum(r["claims"] for r in ok)
        removed = Counter()
        flags = Counter()
        for r in ok:
            removed.update(r["dropped"])
            flags.update(r["style_flags"])
        summary[code] = {
            "outputs": len(runs),
            "valid": len(ok),
            "attempts_1": sum(r["attempts"] == 1 for r in ok),
            "citation_repair": dict(
                Counter(r["citation_repair"] for r in ok if r["citation_repair"])
            ),
            "kept": sum(r["grounded"] is not None for r in ok),
            "claims": claims,
            "claims_removed": sum(removed.values()),
            "removed_share": round(sum(removed.values()) / claims, 3) if claims else None,
            "removed_by_reason": dict(removed),
            "style_flags": dict(flags),
            "style_flags_total": sum(flags.values()),
        }
    return summary


async def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--a", default="story_analysis_v1")
    ap.add_argument("--b", default="story_analysis_v2")
    ap.add_argument("--label", required=True)
    args = ap.parse_args()
    llm = make_llm(get_settings())
    if llm is None:
        raise SystemExit("Set LLM_BASE_URL to a running model server.")

    stories = []
    async with write_sessionmaker()() as session:
        rows = (
            await session.scalars(
                select(Story)
                .where(Story.article_count >= 2, Story.source_count >= 2)
                .order_by(Story.id)
            )
        ).all()
        for story in rows:
            sources = select_sources(await story_members(session, story.id))
            for s in sources:
                s["text"] = source_text(s)
            by_n = {s["n"]: s for s in sources}
            entry = {"story_id": story.id, "articles": story.article_count}
            for key, prompt in (("a", args.a), ("b", args.b)):
                entry[key] = await run_prompt(llm, prompt, sources, by_n)
                print(f"story {story.id} {prompt} done", flush=True)
            stories.append(entry)

    report = {
        "generated_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "model": args.label,
        "a": load_prompt(args.a).version,
        "b": load_prompt(args.b).version,
        "note": "One sample per prompt and story; outputs vary between runs.",
        "summary": {"a": summarise(stories, "a"), "b": summarise(stories, "b")},
        "stories": stories,
    }
    path = RESULTS / f"story_prompts_{args.a}_vs_{args.b}_{args.label}.json"
    path.write_text(json.dumps(report, ensure_ascii=False, indent=2, default=str))
    print(json.dumps(report["summary"], ensure_ascii=False, indent=1))
    print(f"written {path}")
    await llm.aclose()


if __name__ == "__main__":
    asyncio.run(main())
