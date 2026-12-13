"""Pydantic schemas that validate every model output before it is stored."""

import re
from typing import Literal

from pydantic import BaseModel, Field, field_validator

CATEGORIES = (
    "politics",
    "economy",
    "business",
    "finance",
    "technology",
    "society",
    "world",
    "law",
    "health",
    "energy",
    "sports",
    "culture",
)
Category = Literal[
    "politics",
    "economy",
    "business",
    "finance",
    "technology",
    "society",
    "world",
    "law",
    "health",
    "energy",
    "sports",
    "culture",
]
Sentiment = Literal["positive", "neutral", "negative"]

_URL = re.compile(r"https?://\S+")


class LLMArticleOutput(BaseModel):
    """What the LLM must return for one article (enforced via JSON schema)."""

    summary: str = Field(min_length=20, max_length=700)
    keywords: list[str] = Field(min_length=1, max_length=8)
    category: Category
    sentiment: Sentiment

    @field_validator("summary")
    @classmethod
    def _clean_summary(cls, v: str) -> str:
        # Defence in depth against injected links in generated text.
        v = _URL.sub("", v).strip()
        # A straight " inside a quotation ends the JSON string early, leaving a fragment
        # like 'თბილისში „შაბათის მარშის'. Reject it so the repair retry runs.
        if v.count("„") > v.count("“") or v.endswith(("„", "“", "«", "(")):
            raise ValueError("summary is truncated (unbalanced quotation)")
        if len(v) < 60 and not v.endswith((".", "!", "?", "…")):
            raise ValueError("summary is not a complete sentence")
        return v

    @field_validator("keywords")
    @classmethod
    def _clean_keywords(cls, v: list[str]) -> list[str]:
        seen: dict[str, str] = {}
        for kw in v:
            kw = kw.strip().strip("#.,;:\"'")
            if 1 < len(kw) <= 40 and kw.casefold() not in seen:
                seen[kw.casefold()] = kw
        if not seen:
            raise ValueError("no valid keywords")
        return list(seen.values())[:6]


class AnalysisResult(BaseModel):
    """Structured analysis stored in `article_analyses`."""

    summary: str | None
    summary_method: Literal["llm", "extractive", "none"]
    category: str
    category_confidence: float | None
    category_method: Literal["embedding", "llm", "source"]
    sentiment: Sentiment | None
    sentiment_method: Literal["llm"] | None
    keywords: list[str]
    language: str
    input_scope: Literal["lead", "excerpt", "title"]
    model_version: str
    prompt_version: str | None
    latency_ms: int
    embedding: list[float] | None


class Citation(BaseModel):
    index: int
    article_id: int
    title: str
    source: str
    url: str
    published_at: str


class GroundedAnswer(BaseModel):
    """LLM output for RAG answers: claims must cite the provided sources by number."""

    answer: str = Field(min_length=1, max_length=2500)
    cited: list[int] = Field(default_factory=list, max_length=12)
    insufficient: bool = False


class ReportSummary(BaseModel):
    overview: str = Field(min_length=20, max_length=1500)
    developments: list[str] = Field(min_length=1, max_length=6)


class CoverageDifference(BaseModel):
    aspect: str = Field(min_length=2, max_length=80)
    detail: str = Field(min_length=10, max_length=450)


class StoryAnalysisOutput(BaseModel):
    """Multi-source story analysis. Every claim carries inline [n] source numbers;
    `app.services.story_analysis` then checks citations and factual grounding."""

    title: str = Field(min_length=5, max_length=160)
    overview: str = Field(min_length=30, max_length=1400)
    key_developments: list[str] = Field(default_factory=list, max_length=5)
    main_topics: list[str] = Field(default_factory=list, max_length=5)
    key_facts: list[str] = Field(default_factory=list, max_length=5)
    coverage_differences: list[CoverageDifference] = Field(default_factory=list, max_length=4)
    conflicts: list[str] = Field(default_factory=list, max_length=3)
    uncertain: list[str] = Field(default_factory=list, max_length=3)
    latest_development: str | None = Field(default=None, max_length=450)

    @field_validator("title", "overview", "latest_development")
    @classmethod
    def _no_links(cls, v: str | None) -> str | None:
        return _URL.sub("", v).strip() if v else v

    @field_validator("overview")
    @classmethod
    def _complete(cls, v: str) -> str:
        if v.count("„") > v.count("“") or v.endswith(("„", "“", "«", "(")):
            raise ValueError("overview is truncated (unbalanced quotation)")
        return v

    @field_validator("main_topics")
    @classmethod
    def _topics(cls, v: list[str]) -> list[str]:
        out: dict[str, str] = {}
        for t in v:
            t = t.strip().strip("#.,;:\"'")
            if 1 < len(t) <= 40:
                out.setdefault(t.casefold(), t)
        return list(out.values())
