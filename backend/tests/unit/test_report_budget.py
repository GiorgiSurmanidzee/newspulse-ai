"""Georgian overviews need a larger token budget than English ones (regression)."""

import json
from datetime import date

from app.ai.providers import LLMResponse
from app.services.reports import (
    SUMMARY_MAX_TOKENS,
    SUMMARY_MAX_TOKENS_NON_LATIN,
    summarize_day,
)

DEVELOPMENTS = [
    {"index": 1, "source": "IPN", "title": "Inflation slows", "summary": "Inflation fell."},
    {"index": 2, "source": "BM", "title": "Bank keeps rate", "summary": "Rate unchanged."},
]


class RecordingLLM:
    model_name = "stub-llm"

    def __init__(self) -> None:
        self.budgets: list[int] = []

    async def complete_json(self, messages, schema, max_tokens=400, temperature=0.2):
        self.budgets.append(max_tokens)
        body = {
            "overview": "Prices eased [1] while the rate held [2].",
            "developments": ["Inflation slowed [1]."],
        }
        return LLMResponse(content=json.dumps(body), latency_ms=1)


async def test_georgian_summary_gets_the_larger_budget() -> None:
    llm = RecordingLLM()
    assert await summarize_day(llm, date(2026, 12, 12), DEVELOPMENTS, "English")
    assert await summarize_day(llm, date(2026, 12, 12), DEVELOPMENTS, "Georgian (ქართული)")
    assert llm.budgets == [SUMMARY_MAX_TOKENS, SUMMARY_MAX_TOKENS_NON_LATIN]
    assert SUMMARY_MAX_TOKENS_NON_LATIN >= 3 * SUMMARY_MAX_TOKENS
