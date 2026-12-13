"""Multi-source story analysis written by the local LLM, then checked before storing.

Input: up to MAX_SOURCES stored fields per story (headline + our AI summary, or the
publisher excerpt); article text is never stored or re-fetched here.

Checks applied to every generated claim (sentence or list item), in this order:
1. citations: it cites at least one source and only numbers that exist;
2. numbers: every figure in it appears in the text of a source it cites;
3. names: every capitalised Latin-script name in it appears in a cited source;
4. coverage differences and conflicts cite at least two different publishers.
Claims that fail are dropped and counted in `checks`. If no grounded overview
sentence is left, the analysis is stored as failed and retried on a later run.
"""

import re
import time
from datetime import datetime, timedelta

from pydantic import ValidationError
from sqlalchemy import func, or_, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.ai.prompts import load_prompt
from app.ai.providers import LLMError, LLMProvider, extract_json
from app.ai.schemas import StoryAnalysisOutput
from app.core.logging import get_logger
from app.core.time import TBILISI, utcnow
from app.models import Article, Source, Story, StoryAnalysis, StoryArticle
from app.repositories.articles import latest_analysis_subquery

log = get_logger(__name__)

PROMPT = "story_analysis_v2"
MAX_SOURCES = 10
# Output languages, Georgian (the site default) first; English only if time remains.
LANGUAGES = {"ka": "Georgian (ქართული)", "en": "English"}
# Georgian script costs ~3-4x the tokens of English for the same text.
MAX_TOKENS = {"en": 1000, "ka": 2600}
ACTIVE_DAYS = 7

_CITE = re.compile(r"\[(\d+(?:\s*,\s*\d+)*)\]")
_NUM = re.compile(r"\d+(?:[.,\s]\d{3})*(?:[.,]\d+)?")
_LATIN_NAME = re.compile(r"(?<![\w.])([A-Z][a-zA-Z]{2,})")
_SENTENCE = re.compile(r"(?<=[.!?…])\s+")
_NAME_STOP = frozenset(
    {"The", "This", "That", "These", "According", "Meanwhile", "However", "Both", "While",
     "Other", "Some", "After", "Before", "During", "There", "Also"}
)  # fmt: skip


# ---------------------------------------------------------------- pure grounding checks


def cited(text: str) -> set[int]:
    return {int(n) for group in _CITE.findall(text) for n in group.split(",")}


def numbers(text: str) -> set[str]:
    """Figures in a text, normalised: '1,600' / '1 600' / '1600' -> '1600'."""
    text = _CITE.sub(" ", text)
    out = set()
    for raw in _NUM.findall(text):
        n = re.sub(r"(?<=\d)[,\s](?=\d{3}\b)", "", raw).replace(",", ".")
        out.add(n.rstrip("0").rstrip(".") if "." in n else n)
    return out


def latin_names(text: str) -> set[str]:
    """Capitalised Latin-script words that are not at the start of a sentence."""
    names: set[str] = set()
    for sentence in _SENTENCE.split(_CITE.sub(" ", text)):
        for m in _LATIN_NAME.finditer(sentence):
            if m.start() > 0 and m.group(1) not in _NAME_STOP:
                names.add(m.group(1))
    return names


def _is_latin(text: str) -> bool:
    letters = [c for c in text if c.isalpha()]
    return bool(letters) and sum(c.isascii() for c in letters) / len(letters) > 0.6


_LETTER = re.compile(r"[^\W\d_]")
MIN_CLAIM_LETTERS = 8
_LEADING_CITES = re.compile(r"(?:\[\d+(?:\s*,\s*\d+)*\]\s*)+")


def split_sentences(text: str) -> list[str]:
    """Sentences, with a citation written after the full stop ("... rose. [2]") kept
    on its sentence instead of becoming a sentence of its own."""
    parts: list[str] = []
    for piece in _SENTENCE.split(text.strip()):
        piece = piece.strip()
        lead = _LEADING_CITES.match(piece)
        if parts and lead:  # citations that belong to the previous sentence
            parts[-1] = f"{parts[-1]} {lead.group(0).strip()}"
            piece = piece[lead.end() :].strip()
        if piece:
            parts.append(piece)
    return parts


def check_claim(
    claim: str,
    sources: dict[int, dict],
    min_publishers: int = 1,
) -> str | None:
    """Return the reason a claim is not grounded, or None when it passes."""
    if len(_LETTER.findall(_CITE.sub("", claim))) < MIN_CLAIM_LETTERS:
        return "no_text"  # e.g. a bare "[1, 2]"
    refs = cited(claim)
    if not refs:
        return "no_citation"
    if not refs <= sources.keys():
        return "unknown_citation"
    # The model saw publisher, publication time and text, and is asked to say who
    # reported what, so all three count as support.
    support = " ".join(
        f"{sources[n].get('publisher_name', '')} {_when(sources[n])} {sources[n]['text']}"
        for n in refs
    )
    if not numbers(claim) <= numbers(support):
        return "unsupported_number"
    # Names are checked against Latin-script sources only: an English sentence about
    # Georgian-script sources necessarily transliterates (ქედა -> Keda), which a
    # string match cannot verify, so it is not counted as a failure.
    latin_support = " ".join(
        f"{sources[n].get('publisher_name', '')} {sources[n]['text']}"
        for n in refs
        if _is_latin(sources[n]["text"])
    ).lower()
    if latin_support and any(name.lower()[:5] not in latin_support for name in latin_names(claim)):
        return "unsupported_name"
    if len({sources[n]["publisher"] for n in refs}) < min_publishers:
        return "single_publisher"
    return None


def ground(out: StoryAnalysisOutput, sources: dict[int, dict]) -> tuple[dict | None, dict]:
    """Keep only grounded claims. Returns (payload or None if nothing usable, checks)."""
    dropped: dict[str, int] = {}
    removed: list[dict] = []  # kept in `checks` for review and the evaluation

    def reject(field: str, text: str, reason: str) -> None:
        dropped[reason] = dropped.get(reason, 0) + 1
        removed.append({"field": field, "reason": reason, "text": text[:300]})

    def keep(field: str, items: list[str], min_publishers: int = 1) -> list[str]:
        kept = []
        for item in items:
            reason = check_claim(item, sources, min_publishers)
            if reason:
                reject(field, item, reason)
            else:
                kept.append(item.strip())
        return kept

    overview = keep("overview", split_sentences(out.overview))
    if not overview:
        return None, {"dropped": dropped, "removed": removed, "overview": "ungrounded"}
    differences = []
    for d in out.coverage_differences:
        reason = check_claim(d.detail, sources, min_publishers=2)
        if reason:
            reject("coverage_differences", d.detail, reason)
        else:
            differences.append({"aspect": d.aspect.strip(), "detail": d.detail.strip()})
    latest = keep("latest_development", [out.latest_development]) if out.latest_development else []
    payload = {
        "title": out.title.strip(),
        "overview": " ".join(overview),
        "key_developments": keep("key_developments", out.key_developments),
        "main_topics": out.main_topics,
        "key_facts": keep("key_facts", out.key_facts),
        "coverage_differences": differences,
        "conflicts": keep("conflicts", out.conflicts, min_publishers=2),
        "uncertain": keep("uncertain", out.uncertain),
        "latest_development": latest[0] if latest else None,
    }
    total_claims = (
        len(split_sentences(out.overview))
        + len(out.key_developments)
        + len(out.key_facts)
        + len(out.coverage_differences)
        + len(out.conflicts)
        + len(out.uncertain)
        + (1 if out.latest_development else 0)
    )
    return payload, {"dropped": dropped, "removed": removed, "claims": total_claims}


def select_sources(members: list[dict]) -> list[dict]:
    """Up to MAX_SOURCES members: every publisher's newest article first, then the
    newest of the rest; numbered in chronological order (matches the timeline)."""
    newest_first = sorted(members, key=lambda m: (m["published_at"], m["id"]), reverse=True)
    picked: list[dict] = []
    seen_publishers: set[str] = set()
    for m in newest_first:
        if m["publisher"] not in seen_publishers:
            picked.append(m)
            seen_publishers.add(m["publisher"])
    for m in newest_first:
        if len(picked) >= MAX_SOURCES:
            break
        if m not in picked:
            picked.append(m)
    picked = sorted(picked[:MAX_SOURCES], key=lambda m: (m["published_at"], m["id"]))
    return [{**m, "n": n} for n, m in enumerate(picked, start=1)]


def _when(m: dict) -> str:
    return m["published_at"].astimezone(TBILISI).strftime("%Y-%m-%d %H:%M")


_CUT = re.compile(r"\s*(?:…|\.\.\.)\s*$")
_LAST_SENTENCE_END = re.compile(r"^(.*[.!?])(?:\s|$)", re.S)


def complete_text(body: str | None) -> str:
    """Drop the cut-off tail of a truncated excerpt ("... ანგარიშებზე კიბერი…"), so the
    model never sees, and copies, half a sentence. Keeps whole sentences only."""
    if not body or not _CUT.search(body):
        return body or ""
    head = _CUT.sub("", body)
    m = _LAST_SENTENCE_END.match(head)
    return m.group(1).strip() if m else ""


def source_text(m: dict) -> str:
    body = m["summary"] if m.get("summary_method") == "llm" and m.get("summary") else m["excerpt"]
    return f"{m['title']}. {complete_text(body)}".strip()


_STRAIGHT_QUOTED = re.compile(r'"([^"\n]{1,300})"')


def georgian_quotes(value):
    """Georgian typography: "x" -> „x“, in every string of a grounded payload."""
    if isinstance(value, str):
        return _STRAIGHT_QUOTED.sub(r"„\1“", value)
    if isinstance(value, list):
        return [georgian_quotes(v) for v in value]
    if isinstance(value, dict):
        return {k: georgian_quotes(v) for k, v in value.items()}
    return value


def format_sources(sources: list[dict]) -> str:
    lines = []
    for s in sources:
        lines.append(f"[{s['n']}] {s['publisher_name']} ({_when(s)}): {s['text']}")
    return "\n".join(lines)


def needs_analysis(
    story_article_count: int,
    story_publishers: int,
    last: dict | None,
    now: datetime,
) -> bool:
    """Regenerate only when something meaningful changed since the last analysis:
    no analysis yet, a new publisher joined, two or more new articles, or one new
    article and the analysis is older than six hours."""
    if last is None:
        return True
    new_articles = story_article_count - last["article_count"]
    if new_articles <= 0:
        return False
    if story_publishers > last["publishers"] or new_articles >= 2:
        return True
    return now - last["generated_at"] >= timedelta(hours=6)


# ---------------------------------------------------------------- LLM call


async def generate(
    llm: LLMProvider,
    sources: list[dict],
    language: str,
    code: str,
    prompt_name: str | None = None,
) -> tuple[StoryAnalysisOutput, int]:
    """One structured call plus one targeted repair retry. Returns (output, attempts).
    `prompt_name` overrides the default prompt (used by the prompt comparison eval)."""
    prompt = load_prompt(prompt_name or PROMPT)
    messages = prompt.build_messages(language=language, sources=format_sources(sources))
    schema = StoryAnalysisOutput.model_json_schema()
    last_error: Exception | None = None
    for attempt in range(2):
        raw = ""
        try:
            resp = await llm.complete_json(messages, schema, max_tokens=MAX_TOKENS[code])
            raw = resp.content
            return StoryAnalysisOutput.model_validate(extract_json(raw)), attempt + 1
        except (ValidationError, ValueError) as exc:
            last_error = exc
            log.info("story.invalid_output", attempt=attempt, error=str(exc)[:200])
            messages = [
                *messages,
                {"role": "assistant", "content": raw},
                {
                    "role": "user",
                    "content": (
                        f"The output was invalid ({str(exc)[:200]}). Return the complete "
                        'corrected JSON only. Use „…“ for quotations, never the " character.'
                    ),
                },
            ]
    raise ValueError(f"story analysis failed validation: {last_error}")


def _kept(check: dict) -> int:
    return check.get("claims", 0) - len(check.get("removed", []))


async def repair_citations(
    llm: LLMProvider,
    sources: list[dict],
    language: str,
    code: str,
    out: StoryAnalysisOutput,
    uncited: list[str],
    prompt_name: str | None = None,
) -> StoryAnalysisOutput | None:
    """One extra call when sentences came back without [n]: ask the model to add the
    source numbers that support them, or delete them. The repaired output goes through
    the same grounding checks, so a citation added here must still pass the number and
    name checks. Returns None if the reply is not valid."""
    prompt = load_prompt(prompt_name or PROMPT)
    messages = prompt.build_messages(language=language, sources=format_sources(sources))
    listed = "\n".join(f"- {t}" for t in uncited)
    messages += [
        {"role": "assistant", "content": out.model_dump_json()},
        {
            "role": "user",
            "content": (
                "These sentences have no source numbers and will be deleted:\n"
                f"{listed}\n\n"
                "Return the complete JSON again. End each of them with the number(s) of the "
                "sources that state it, e.g. [2] or [1, 3]. Delete any of them that no source "
                "states. Do not change anything else."
            ),
        },
    ]
    try:
        resp = await llm.complete_json(
            messages, StoryAnalysisOutput.model_json_schema(), max_tokens=MAX_TOKENS[code]
        )
        return StoryAnalysisOutput.model_validate(extract_json(resp.content))
    except (LLMError, ValidationError, ValueError) as exc:
        log.info("story.citation_repair_invalid", error=str(exc)[:200])
        return None


async def analyse_language(
    llm: LLMProvider,
    sources: list[dict],
    by_n: dict[int, dict],
    language: str,
    code: str,
    prompt_name: str | None = None,
) -> tuple[dict | None, dict]:
    """Generate, ground, and when sentences lack citations, try one citation repair.
    The repaired version is used only if it keeps more grounded claims."""
    out, attempts = await generate(llm, sources, language, code, prompt_name=prompt_name)
    grounded, check = ground(out, by_n)
    uncited = [r["text"] for r in check["removed"] if r["reason"] == "no_citation"]
    if uncited:
        fixed = await repair_citations(llm, sources, language, code, out, uncited, prompt_name)
        repaired, repaired_check = ground(fixed, by_n) if fixed else (None, {})
        if repaired is not None and (grounded is None or _kept(repaired_check) > _kept(check)):
            grounded, check = repaired, {**repaired_check, "first_try": check["dropped"]}
            check["citation_repair"] = "used"
        else:
            check["citation_repair"] = "not_better" if fixed else "invalid"
    check["attempts"] = attempts
    if grounded and code == "ka":
        grounded = georgian_quotes(grounded)
    return grounded, check


# ---------------------------------------------------------------- database job


async def _eligible_stories(session: AsyncSession, now: datetime, max_attempts: int) -> list:
    failed_out = (
        select(StoryAnalysis.id)
        .where(
            StoryAnalysis.story_id == Story.id,
            StoryAnalysis.member_fingerprint == Story.member_fingerprint,
            or_(StoryAnalysis.status == "completed", StoryAnalysis.attempts >= max_attempts),
        )
        .exists()
    )
    return list(
        (
            await session.execute(
                select(Story)
                .where(
                    Story.article_count >= 2,
                    Story.source_count >= 2,
                    Story.last_published_at >= now - timedelta(days=ACTIVE_DAYS),
                    ~failed_out,
                )
                .order_by(Story.last_published_at.desc(), Story.source_count.desc())
                .limit(50)
            )
        ).scalars()
    )


async def _last_completed(session: AsyncSession, story_id: int) -> dict | None:
    row = (
        await session.execute(
            select(StoryAnalysis)
            .where(StoryAnalysis.story_id == story_id, StoryAnalysis.status == "completed")
            .order_by(StoryAnalysis.generated_at.desc())
            .limit(1)
        )
    ).scalar_one_or_none()
    if row is None:
        return None
    publishers = len({s.get("publisher") for s in row.sources})
    return {
        "article_count": row.article_count,
        "publishers": publishers,
        "generated_at": row.generated_at,
    }


async def story_members(session: AsyncSession, story_id: int) -> list[dict]:
    la = latest_analysis_subquery()
    rows = await session.execute(
        select(
            Article.id,
            Article.title,
            Article.excerpt,
            Article.published_at,
            func.coalesce(Source.publisher, Source.slug).label("publisher"),
            func.coalesce(Source.publisher_name, Source.name).label("publisher_name"),
            la.c.summary,
            la.c.summary_method,
        )
        .join(StoryArticle, StoryArticle.article_id == Article.id)
        .join(Source, Source.id == Article.source_id)
        .outerjoin(la, la.c.article_id == Article.id)
        .where(StoryArticle.story_id == story_id)
    )
    return [dict(r._mapping) for r in rows]


async def analyse_story(
    sessionmaker: async_sessionmaker[AsyncSession],
    llm: LLMProvider,
    story: dict,
    deadline: float,
) -> str:
    """Analyse one story; returns completed | failed.

    No database connection is held while the model writes (minutes on CPU): Neon closes
    idle connections, so the members are read in one short session and the result is
    saved in another."""
    async with sessionmaker() as session:
        members = await story_members(session, story["id"])
    sources = select_sources(members)
    for s in sources:
        s["text"] = source_text(s)
    by_n = {s["n"]: s for s in sources}
    payload: dict[str, dict] = {}
    checks: dict[str, dict] = {}
    error = None
    for code, language in LANGUAGES.items():
        if payload and time.monotonic() > deadline:
            checks[code] = {"skipped": "time_budget"}
            continue
        try:
            grounded, check = await analyse_language(llm, sources, by_n, language, code)
        except (LLMError, ValueError) as exc:
            error = f"{code}: {exc}"[:500]
            checks[code] = {"error": type(exc).__name__}
            continue
        checks[code] = check
        if grounded:
            payload[code] = grounded
        else:
            error = f"{code}: no grounded overview"

    status = "completed" if payload else "failed"
    values = {
        "story_id": story["id"],
        "member_fingerprint": story["member_fingerprint"],
        "status": status,
        "attempts": 1,
        "article_count": story["article_count"],
        "model_version": f"{llm.model_name}|{load_prompt(PROMPT).version}",
        "prompt_version": load_prompt(PROMPT).version,
        "payload": payload,
        "sources": [
            {"n": s["n"], "article_id": s["id"], "publisher": s["publisher"]} for s in sources
        ],
        "checks": checks,
        "error": None if payload else error,
        "generated_at": utcnow(),
    }
    stmt = insert(StoryAnalysis).values(**values)
    async with sessionmaker() as session:
        await session.execute(
            stmt.on_conflict_do_update(
                constraint="uq_story_analyses_story_id_member_fingerprint",
                set_={
                    **{k: stmt.excluded[k] for k in values if k not in ("story_id", "attempts")},
                    "attempts": StoryAnalysis.attempts + 1,
                },
                # Never overwrite a completed analysis of the same members with a failure.
                where=StoryAnalysis.status != "completed",
            )
        )
        await session.commit()
    log.info("story.analysed", story_id=story["id"], status=status, checks=checks)
    return status


async def analyse_stories(
    sessionmaker: async_sessionmaker[AsyncSession],
    llm: LLMProvider,
    max_stories: int = 4,
    max_attempts: int = 3,
    time_budget_seconds: int = 300,
) -> dict[str, int]:
    deadline = time.monotonic() + time_budget_seconds
    outcome = {"completed": 0, "failed": 0, "unchanged": 0}
    now = utcnow()
    todo: list[dict] = []
    async with sessionmaker() as session:  # short read; closed before any model call
        for story in await _eligible_stories(session, now, max_attempts):
            last = await _last_completed(session, story.id)
            if not needs_analysis(story.article_count, story.source_count, last, now):
                outcome["unchanged"] += 1
                continue
            todo.append(
                {
                    "id": story.id,
                    "member_fingerprint": story.member_fingerprint,
                    "article_count": story.article_count,
                }
            )
    for story in todo[:max_stories]:
        if time.monotonic() > deadline:
            break
        status = await analyse_story(sessionmaker, llm, story, deadline)
        outcome[status] += 1
    return outcome
