from __future__ import annotations

import asyncio
import json
import logging
import re
from abc import ABC, abstractmethod
from typing import Any

import httpx
from pydantic import ValidationError

from app.config import settings
from app.domain.schemas import LlmNormalizationResult
from app.normalization.coerce import coerce_llm_result
from app.normalization.prompts import SYSTEM_PROMPT

logger = logging.getLogger(__name__)


class NormalizationError(Exception):
    pass


def _parse_json(text: str) -> dict[str, Any]:
    text = text.strip()
    fence = re.search(r"```(?:json)?\s*([\s\S]*?)\s*```", text)
    if fence:
        text = fence.group(1)
    return json.loads(text)


class WebhookNormalizer(ABC):
    @abstractmethod
    async def normalize(self, payload: dict[str, Any]) -> LlmNormalizationResult:
        pass

    async def _normalize_with_retry(
        self,
        payload: dict[str, Any],
        repair: bool,
        complete_fn,
    ) -> LlmNormalizationResult:
        user_content = json.dumps(payload, indent=2)
        if repair:
            user_content = (
                "Your previous response was invalid. Return ONLY valid JSON matching the schema.\n\n"
                + user_content
            )

        text = await complete_fn(user_content)
        data = coerce_llm_result(_parse_json(text), payload)

        try:
            return LlmNormalizationResult.model_validate(data)
        except ValidationError as exc:
            if not repair:
                logger.warning("LLM validation failed, retrying: %s", exc)
                return await self._normalize_with_retry(payload, True, complete_fn)
            raise NormalizationError(f"Invalid LLM output: {exc}") from exc


class OllamaNormalizer(WebhookNormalizer):
    """Free local LLM via Ollama (no API key)."""

    def __init__(self) -> None:
        self._base_url = settings.ollama_base_url.rstrip("/")
        self._model = settings.ollama_model

    async def normalize(self, payload: dict[str, Any]) -> LlmNormalizationResult:
        async def complete(user_content: str) -> str:
            async with httpx.AsyncClient(timeout=180.0) as client:
                response = await client.post(
                    f"{self._base_url}/api/chat",
                    json={
                        "model": self._model,
                        "messages": [
                            {"role": "system", "content": SYSTEM_PROMPT},
                            {"role": "user", "content": user_content},
                        ],
                        "stream": False,
                        "format": "json",
                    },
                )
                response.raise_for_status()
                body = response.json()
                return body["message"]["content"]

        return await self._normalize_with_retry(payload, False, complete)


class GroqNormalizer(WebhookNormalizer):
    """Free cloud tier via Groq OpenAI-compatible API (https://console.groq.com)."""

    def __init__(self) -> None:
        if not settings.groq_api_key:
            raise NormalizationError("GROQ_API_KEY is not configured")
        self._api_key = settings.groq_api_key
        self._model = settings.groq_model

    async def normalize(self, payload: dict[str, Any]) -> LlmNormalizationResult:
        async def complete(user_content: str) -> str:
            async with httpx.AsyncClient(timeout=60.0) as client:
                response = await client.post(
                    "https://api.groq.com/openai/v1/chat/completions",
                    headers={"Authorization": f"Bearer {self._api_key}"},
                    json={
                        "model": self._model,
                        "messages": [
                            {"role": "system", "content": SYSTEM_PROMPT},
                            {"role": "user", "content": user_content},
                        ],
                        "response_format": {"type": "json_object"},
                        "temperature": 0,
                    },
                )
                response.raise_for_status()
                body = response.json()
                return body["choices"][0]["message"]["content"]

        return await self._normalize_with_retry(payload, False, complete)


class AnthropicNormalizer(WebhookNormalizer):
    """Paid Anthropic Claude (optional provider)."""

    def __init__(self) -> None:
        if not settings.anthropic_api_key:
            raise NormalizationError("ANTHROPIC_API_KEY is not configured")
        import anthropic

        self._client = anthropic.Anthropic(api_key=settings.anthropic_api_key)
        self._model = settings.anthropic_model

    async def normalize(self, payload: dict[str, Any]) -> LlmNormalizationResult:
        async def complete(user_content: str) -> str:
            def _call() -> str:
                message = self._client.messages.create(
                    model=self._model,
                    max_tokens=2048,
                    system=SYSTEM_PROMPT,
                    messages=[{"role": "user", "content": user_content}],
                )
                return "".join(
                    block.text for block in message.content if block.type == "text"
                )

            return await asyncio.to_thread(_call)

        return await self._normalize_with_retry(payload, False, complete)


def get_normalizer() -> WebhookNormalizer:
    provider = settings.llm_provider.lower().strip()
    if provider == "ollama":
        return OllamaNormalizer()
    if provider == "groq":
        return GroqNormalizer()
    if provider == "anthropic":
        return AnthropicNormalizer()
    raise NormalizationError(
        f"Unknown LLM_PROVIDER={provider!r}. Use ollama, groq, or anthropic."
    )
