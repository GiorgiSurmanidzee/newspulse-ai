"""Provider-independent LLM access.

Everything speaks the OpenAI-compatible Chat Completions protocol, which both the
local llama.cpp `llama-server` and many hosted providers implement. Swapping models
or providers is a configuration change (LLM_BASE_URL / LLM_MODEL), not a code change.
"""

import json
import time
from dataclasses import dataclass
from typing import Protocol

import httpx

from app.core.logging import get_logger

log = get_logger(__name__)


@dataclass(slots=True)
class LLMResponse:
    content: str
    latency_ms: int
    prompt_tokens: int | None = None
    completion_tokens: int | None = None


class LLMError(Exception):
    pass


class LLMProvider(Protocol):
    """Structural interface ("duck typing with type checking"): any class with this
    method signature is accepted; no inheritance required."""

    model_name: str

    async def complete_json(
        self,
        messages: list[dict[str, str]],
        schema: dict,
        max_tokens: int = 400,
        temperature: float = 0.2,
    ) -> LLMResponse: ...


class OpenAICompatibleProvider:
    def __init__(
        self,
        base_url: str,
        model: str,
        api_key: str | None = None,
        timeout: float = 180.0,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self.model_name = model
        headers = {"Authorization": f"Bearer {api_key}"} if api_key else {}
        self._client = httpx.AsyncClient(
            base_url=base_url.rstrip("/"), headers=headers, timeout=timeout, transport=transport
        )

    async def aclose(self) -> None:
        await self._client.aclose()

    async def complete_json(
        self,
        messages: list[dict[str, str]],
        schema: dict,
        max_tokens: int = 400,
        temperature: float = 0.2,
    ) -> LLMResponse:
        payload = {
            "model": self.model_name,
            "messages": messages,
            "temperature": temperature,
            "max_tokens": max_tokens,
            # Grammar-constrained decoding in llama.cpp: output is forced to match the schema.
            "response_format": {
                "type": "json_schema",
                "json_schema": {"name": "result", "schema": schema, "strict": True},
            },
            # Qwen-style "thinking" models: disable reasoning traces (cost + latency).
            "chat_template_kwargs": {"enable_thinking": False},
        }
        started = time.perf_counter()
        try:
            resp = await self._client.post("/v1/chat/completions", json=payload)
            resp.raise_for_status()
        except httpx.HTTPError as exc:
            raise LLMError(f"LLM request failed: {type(exc).__name__}") from exc
        data = resp.json()
        try:
            content = data["choices"][0]["message"]["content"]
        except (KeyError, IndexError, TypeError) as exc:
            raise LLMError("Malformed LLM response") from exc
        usage = data.get("usage") or {}
        return LLMResponse(
            content=content or "",
            latency_ms=int((time.perf_counter() - started) * 1000),
            prompt_tokens=usage.get("prompt_tokens"),
            completion_tokens=usage.get("completion_tokens"),
        )


def extract_json(text: str) -> dict:
    """Parse a JSON object, tolerating code fences or leading prose from weaker models."""
    text = text.strip()
    if text.startswith("```"):
        text = text.strip("`")
        text = text[text.find("{") :]
    start, end = text.find("{"), text.rfind("}")
    if start == -1 or end == -1:
        raise ValueError("No JSON object in model output")
    return json.loads(text[start : end + 1])
