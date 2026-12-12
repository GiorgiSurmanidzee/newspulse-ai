"""Deterministic per-article analysis chain.

    language (rule-based) -> embedding -> category (embedding classifier)
      -> [route] enough text and an LLM available?
            yes: LLM summary + keywords + sentiment (schema-validated, 1 repair retry)
            no : no generated summary (labelled 'none'), or a clearly labelled
                 extractive summary where the publisher permits showing excerpts.

A fixed pipeline (instead of an autonomous agent) because every step is known in
advance: it is cheaper, faster, testable and reproducible.
"""

import time
from dataclasses import dataclass

from pydantic import ValidationError

from app.ai.classifier import PrototypeClassifier
from app.ai.embeddings import Embedder
from app.ai.prompts import LANGUAGE_NAMES, load_prompt
from app.ai.providers import LLMError, LLMProvider, extract_json
from app.ai.schemas import AnalysisResult, LLMArticleOutput
from app.collectors.normalize import detect_language, truncate
from app.core.logging import get_logger

log = get_logger(__name__)

MIN_LLM_CHARS = 200  # below this, an LLM summary would just paraphrase the title
LLM_INPUT_CHARS = 1500


class AnalysisError(Exception):
    pass


@dataclass(slots=True)
class ArticleInput:
    title: str
    excerpt: str | None
    lead_text: str | None
    language: str
    display_excerpt: bool = False


class ArticleAnalyzer:
    def __init__(
        self,
        embedder: Embedder,
        llm: LLMProvider | None = None,
        prompt_name: str = "article_analysis_v3",
        use_llm_category: bool = False,
        use_sentiment: bool = True,
    ) -> None:
        self.embedder = embedder
        self.classifier = PrototypeClassifier(embedder)
        self.llm = llm
        self.prompt = load_prompt(prompt_name)
        self.use_llm_category = use_llm_category
        self.use_sentiment = use_sentiment

    @property
    def model_version(self) -> str:
        llm = self.llm.model_name if self.llm else "no-llm"
        return f"{llm}|{self.embedder.model_name.split('/')[-1]}|{self.prompt.version}"

    async def analyze(self, item: ArticleInput) -> AnalysisResult:
        started = time.perf_counter()
        text, scope = _select_input(item)
        language = (
            item.language
            if item.language != "unknown"
            else detect_language(item.title + " " + text)
        )

        embedding = self.embedder.embed_passages([f"{item.title}. {text[:600]}"])[0]
        category, confidence = self.classifier.classify(embedding)
        category_method = "embedding"

        summary: str | None = None
        summary_method = "none"
        keywords: list[str] = []
        sentiment = None

        if self.llm is not None and len(text) >= MIN_LLM_CHARS:
            out = await self._llm_analyze(item.title, text, language)
            summary, summary_method, keywords = out.summary, "llm", out.keywords
            sentiment = out.sentiment if self.use_sentiment else None
            if self.use_llm_category:
                category, confidence, category_method = out.category, None, "llm"
        elif item.display_excerpt and item.excerpt:
            # Labelled extractive fallback, only where the publisher allows excerpts.
            summary, summary_method = truncate(item.excerpt, 300), "extractive"

        return AnalysisResult(
            summary=summary,
            summary_method=summary_method,
            category=category,
            category_confidence=confidence,
            category_method=category_method,
            sentiment=sentiment,
            sentiment_method="llm" if sentiment else None,
            keywords=keywords,
            language=language,
            input_scope=scope,
            model_version=self.model_version,
            prompt_version=self.prompt.version if summary_method == "llm" else None,
            latency_ms=int((time.perf_counter() - started) * 1000),
            embedding=embedding,
        )

    async def _llm_analyze(self, title: str, text: str, language: str) -> LLMArticleOutput:
        messages = self.prompt.build_messages(
            title=title,
            text=text[:LLM_INPUT_CHARS],
            language=LANGUAGE_NAMES.get(language, "the same language as the article"),
        )
        schema = LLMArticleOutput.model_json_schema()
        last_error: Exception | None = None
        for attempt in range(2):  # first try + one repair retry
            raw = ""
            try:
                resp = await self.llm.complete_json(messages, schema, max_tokens=450)
                raw = resp.content
                return LLMArticleOutput.model_validate(extract_json(raw))
            except (ValidationError, ValueError) as exc:
                last_error = exc
                log.info("llm.invalid_output", attempt=attempt, error=str(exc)[:200])
                messages = [
                    *messages,
                    {"role": "assistant", "content": raw},
                    {"role": "user", "content": _repair_instruction(exc)},
                ]
            except LLMError as exc:
                raise AnalysisError(str(exc)) from exc
        raise AnalysisError(f"LLM output failed validation: {last_error}")


def _repair_instruction(exc: Exception) -> str:
    """Tell the model what was wrong, specifically enough to fix it on the retry."""
    if "truncated" in str(exc) or "complete sentence" in str(exc):
        return (
            'Your summary was cut off: a straight double quote (") inside a JSON string '
            "ends the string. Rewrite the whole JSON. In the summary use „...“ for quotations "
            'and never the " character. End the summary with a full stop.'
        )
    return (
        f"The previous output was invalid for the schema ({str(exc)[:200]}). "
        "Return only corrected JSON."
    )


def _select_input(item: ArticleInput) -> tuple[str, str]:
    """Route by available text: lead (in-memory page text) > excerpt > title."""
    if item.lead_text and len(item.lead_text) >= MIN_LLM_CHARS:
        return item.lead_text, "lead"
    if item.excerpt:
        return item.excerpt, "excerpt"
    return item.title, "title"
