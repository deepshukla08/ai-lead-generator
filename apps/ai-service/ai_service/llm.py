"""LLM access behind one method: `complete_json(system, prompt) -> dict`.

Gemini over plain REST (no SDK: one endpoint, one header), with a Redis cache
and a minimum gap between calls so a batch of prospects stays inside a free
tier. `FakeLLM` answers from a function, for tests.
"""

import asyncio
import hashlib
import json
import time
from collections.abc import Callable
from typing import Any, Protocol

import httpx
import redis.asyncio as aioredis
from shared import get_logger

from ai_service.config import AiServiceSettings, get_settings

log = get_logger(__name__)

GEMINI_URL = "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"


class LLMError(Exception):
    """The model could not produce a usable answer."""


class LLM(Protocol):
    model: str

    async def complete_json(self, system: str, prompt: str) -> dict[str, Any]: ...


def _parse_json(text: str) -> dict[str, Any]:
    cleaned = text.strip()
    if cleaned.startswith("```"):
        cleaned = cleaned.strip("`")
        cleaned = cleaned[cleaned.find("{") :]
    start, end = cleaned.find("{"), cleaned.rfind("}")
    if start == -1 or end == -1:
        raise LLMError("model returned no JSON object")
    try:
        value = json.loads(cleaned[start : end + 1])
    except json.JSONDecodeError as exc:
        raise LLMError(f"model returned invalid JSON: {exc}") from exc
    if not isinstance(value, dict):
        raise LLMError("model returned JSON that is not an object")
    return value


class GeminiLLM:
    def __init__(self, settings: AiServiceSettings) -> None:
        if not settings.gemini_api_key:
            raise LLMError("GEMINI_API_KEY is not set")
        self.model = settings.llm_model
        self._settings = settings
        self._lock = asyncio.Lock()
        self._last_call = 0.0
        self._redis = aioredis.from_url(settings.redis_url)

    def _cache_key(self, system: str, prompt: str) -> str:
        digest = hashlib.sha256(f"{self.model}\0{system}\0{prompt}".encode()).hexdigest()
        return f"llm-cache:{digest}"

    async def _cache_get(self, key: str) -> dict[str, Any] | None:
        try:
            raw = await self._redis.get(key)
        except aioredis.RedisError:
            return None
        return json.loads(raw) if raw else None

    async def _cache_set(self, key: str, value: dict[str, Any]) -> None:
        try:
            await self._redis.set(key, json.dumps(value), ex=self._settings.llm_cache_ttl_seconds)
        except aioredis.RedisError:
            log.warning("llm.cache_write_failed")

    async def _throttle(self) -> None:
        async with self._lock:
            wait = self._settings.llm_min_interval_seconds - (time.monotonic() - self._last_call)
            if wait > 0:
                await asyncio.sleep(wait)
            self._last_call = time.monotonic()

    async def complete_json(self, system: str, prompt: str) -> dict[str, Any]:
        key = self._cache_key(system, prompt)
        cached = await self._cache_get(key)
        if cached is not None:
            log.info("llm.cache_hit", model=self.model)
            return cached

        body = {
            "systemInstruction": {"parts": [{"text": system}]},
            "contents": [{"role": "user", "parts": [{"text": prompt}]}],
            "generationConfig": {
                "temperature": self._settings.llm_temperature,
                "responseMimeType": "application/json",
            },
        }
        url = GEMINI_URL.format(model=self.model)
        # The key travels in a header, never the URL, so it cannot leak into logs.
        headers = {"x-goog-api-key": self._settings.gemini_api_key}

        last_error = "unknown error"
        async with httpx.AsyncClient(timeout=self._settings.llm_timeout_seconds) as client:
            for attempt in range(4):
                await self._throttle()
                started = time.monotonic()
                try:
                    response = await client.post(url, json=body, headers=headers)
                except httpx.HTTPError as exc:
                    last_error = exc.__class__.__name__
                    await asyncio.sleep(2**attempt)
                    continue
                if response.status_code in (429, 500, 503):
                    last_error = f"HTTP {response.status_code}"
                    log.warning("llm.retry", status=response.status_code, attempt=attempt)
                    await asyncio.sleep(5 * (attempt + 1))
                    continue
                if response.status_code != 200:
                    raise LLMError(f"Gemini returned HTTP {response.status_code}")
                data = response.json()
                try:
                    text = data["candidates"][0]["content"]["parts"][0]["text"]
                except (KeyError, IndexError) as exc:
                    raise LLMError("Gemini returned no text") from exc
                result = _parse_json(text)
                log.info(
                    "llm.call",
                    model=self.model,
                    ms=round((time.monotonic() - started) * 1000),
                    tokens=data.get("usageMetadata", {}).get("totalTokenCount"),
                )
                await self._cache_set(key, result)
                return result
        raise LLMError(f"Gemini unavailable after retries ({last_error})")


class FakeLLM:
    """Answers with `responder(system, prompt)`. Records every call."""

    model = "fake"

    def __init__(self, responder: Callable[[str, str], dict[str, Any]]) -> None:
        self._responder = responder
        self.calls: list[tuple[str, str]] = []

    async def complete_json(self, system: str, prompt: str) -> dict[str, Any]:
        self.calls.append((system, prompt))
        return self._responder(system, prompt)


_llm: LLM | None = None


def get_llm() -> LLM:
    global _llm
    if _llm is None:
        settings = get_settings()
        if settings.llm_provider == "fake":
            from ai_service.fake_responses import demo_responder

            _llm = FakeLLM(demo_responder)
        else:
            _llm = GeminiLLM(settings)
    return _llm


def set_llm(llm: LLM | None) -> None:
    """Test hook."""
    global _llm
    _llm = llm
