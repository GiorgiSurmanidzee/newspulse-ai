"""Source-grounded question answering over collected news (retrieval-augmented).

1. Deterministic query parsing (terms + time window).
2. Retrieval: Postgres full-text (prefix-aware) + trigram, ranked, top-k.
3. Routing:
   - no relevant hits                 -> mode "insufficient"
   - LLM configured (LLM_BASE_URL)    -> mode "generative": answer with [n] citations,
                                         validated so it can only cite retrieved sources
   - otherwise (production default)   -> mode "extractive": ranked articles with their
                                         stored summaries; no generated answer text
"""

import re

from pydantic import ValidationError
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.prompts import load_prompt
from app.ai.providers import LLMError, LLMProvider, extract_json
from app.ai.schemas import GroundedAnswer
from app.core.logging import get_logger
from app.core.time import utcnow
from app.repositories.articles import ArticleFilters, list_articles
from app.schemas.api import AISearchResponse, ArticleOut, Citation
from app.services.query_parser import parse_query

log = get_logger(__name__)

TOP_K = 8
MIN_RELEVANCE = 0.01
_CITE = re.compile(r"\[(\d+(?:\s*,\s*\d+)*)\]")


async def retrieve(
    session: AsyncSession, question: str, days: int
) -> tuple[list[ArticleOut], list[str], object]:
    parsed = parse_query(question)
    if not parsed.tsquery:
        return [], parsed.terms, parsed.date_from
    from datetime import timedelta

    date_from = parsed.date_from or (utcnow() - timedelta(days=days))
    items, _ = await list_articles(
        session,
        ArticleFilters(q=parsed.tsquery, raw_q=" ".join(parsed.terms), date_from=date_from),
        sort="relevance",
        page=1,
        page_size=TOP_K,
    )
    items = [i for i in items if (i.relevance or 0) >= MIN_RELEVANCE]
    return items, parsed.terms, date_from


def to_citations(items: list[ArticleOut]) -> list[Citation]:
    return [
        Citation(
            index=n,
            article_id=a.id,
            title=a.title,
            source=a.source.name,
            url=a.url,
            published_at=a.published_at,
            summary=a.analysis.summary if a.analysis else None,
            summary_method=a.analysis.summary_method if a.analysis else None,
        )
        for n, a in enumerate(items, start=1)
    ]


def format_sources(citations: list[Citation]) -> str:
    lines = []
    for c in citations:
        body = c.summary or c.title
        lines.append(f"[{c.index}] {c.source}, {c.published_at:%Y-%m-%d}: {c.title}. {body}")
    return "\n".join(lines)


async def generate_grounded_answer(
    llm: LLMProvider, question: str, citations: list[Citation]
) -> GroundedAnswer | None:
    prompt = load_prompt("rag_answer_v1")
    messages = prompt.build_messages(question=question, sources=format_sources(citations))
    try:
        resp = await llm.complete_json(messages, GroundedAnswer.model_json_schema(), max_tokens=500)
        answer = GroundedAnswer.model_validate(extract_json(resp.content))
    except (LLMError, ValidationError, ValueError) as exc:
        log.warning("rag.failed", error=str(exc)[:200])
        return None
    valid = {c.index for c in citations}
    used = {int(n) for group in _CITE.findall(answer.answer) for n in group.split(",")}
    if not answer.insufficient and (not used or not used <= valid):
        log.warning("rag.ungrounded", used=sorted(used))
        return None  # never show an answer that cites nothing or invents sources
    answer.cited = sorted(used & valid)
    return answer


async def answer_question(
    session: AsyncSession, question: str, days: int, llm: LLMProvider | None
) -> AISearchResponse:
    items, terms, date_from = await retrieve(session, question, days)
    citations = to_citations(items)
    now = utcnow()
    if not citations:
        return AISearchResponse(
            mode="insufficient",
            question=question,
            answer=None,
            model=None,
            generated_at=now,
            note="No collected articles match this question. Try other keywords.",
            citations=[],
            interpreted_terms=terms,
            date_from=date_from,
        )
    if llm is not None:
        grounded = await generate_grounded_answer(llm, question, citations)
        if grounded is not None:
            if grounded.insufficient:
                return AISearchResponse(
                    mode="insufficient",
                    question=question,
                    answer=grounded.answer,
                    model=llm.model_name,
                    generated_at=now,
                    note="The model judged the retrieved articles insufficient to answer.",
                    citations=citations,
                    interpreted_terms=terms,
                    date_from=date_from,
                )
            return AISearchResponse(
                mode="generative",
                question=question,
                answer=grounded.answer,
                model=llm.model_name,
                generated_at=now,
                note="AI-generated answer based only on the cited articles. It can contain errors; "
                "check the sources.",
                citations=[c for c in citations if c.index in grounded.cited] or citations,
                interpreted_terms=terms,
                date_from=date_from,
            )
    return AISearchResponse(
        mode="extractive",
        question=question,
        answer=None,
        model=None,
        generated_at=now,
        note="No generated answer: these are the most relevant collected articles, ranked by "
        "full-text relevance, with their stored AI summaries.",
        citations=citations,
        interpreted_terms=terms,
        date_from=date_from,
    )
