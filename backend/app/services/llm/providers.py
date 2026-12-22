"""Concrete LLM providers implemented over raw HTTP (no vendor SDK lock-in)."""

from __future__ import annotations

import json
import math
import re
import time
from collections.abc import AsyncIterator
from email.utils import parsedate_to_datetime

import httpx

from app.core.config import settings
from app.services.llm.base import (
    LLMError,
    LLMProvider,
    LLMRequest,
    LLMResponse,
    ProviderRateLimit,
    StreamResult,
    Tier,
    Usage,
)

_TIERS: tuple[Tier, ...] = ("light", "standard", "heavy")


def _tier_models(csv: str) -> dict[Tier, str]:
    parts = [p.strip() for p in csv.split(",") if p.strip()]
    while len(parts) < 3 and parts:
        parts.append(parts[-1])
    return dict(zip(_TIERS, parts, strict=False))


def _cooldown(resp: httpx.Response) -> int | None:
    """Groq includes reset durations such as 1m2.5s on the last successful request."""
    headers = resp.headers
    if resp.status_code == 429 and (retry := headers.get("retry-after")):
        try:
            seconds = float(retry) if re.fullmatch(r"\d+(?:\.\d+)?", retry) else (
                parsedate_to_datetime(retry).timestamp() - time.time())
            return max(1, math.ceil(seconds))
        except (ValueError, TypeError, OverflowError, OSError):
            pass  # Fall through to the provider-specific reset headers.
    waits = []
    for kind in ("requests", "tokens"):
        if headers.get(f"x-ratelimit-remaining-{kind}") != "0":
            continue
        reset = headers.get(f"x-ratelimit-reset-{kind}", "")
        if not re.fullmatch(r"(?:\d{1,8}(?:\.\d+)?(?:ms|s|m|h|d))+", reset):
            waits.append(60)
            continue
        scale = {"ms": 0.001, "s": 1, "m": 60, "h": 3600, "d": 86400}
        duration = sum(float(n) * scale[u] for n, u in re.findall(r"([\d.]+)(ms|s|m|h|d)", reset))
        waits.append(max(1, math.ceil(duration)))
    return max(waits) if waits else None


def _raise_for(resp: httpx.Response, provider: str) -> None:
    if resp.status_code == 429:
        raise ProviderRateLimit(_cooldown(resp) or 60)
    if resp.status_code >= 400:
        retryable = resp.status_code in (408, 409, 429) or resp.status_code >= 500
        raise LLMError(f"{provider} HTTP {resp.status_code}: {resp.text[:300]}", retryable=retryable)


class OllamaProvider(LLMProvider):
    name = "ollama"
    is_local = True

    def __init__(self, base_url: str | None = None):
        self.base_url = (base_url or settings.ollama_base_url).rstrip("/")
        self.models: dict[Tier, str] = {
            "light": settings.ollama_model_light,
            "standard": settings.ollama_model_standard,
            "heavy": settings.ollama_model_heavy,
        }

    def configured(self) -> bool:
        return bool(self.base_url)

    def model_for(self, tier: Tier) -> str | None:
        return self.models.get(tier)

    def _payload(self, req: LLMRequest, model: str, stream: bool) -> dict:
        payload = {
            "model": model,
            "messages": [{"role": m.role, "content": m.content} for m in req.messages],
            "stream": stream,
            "options": {
                "temperature": req.temperature,
                "num_predict": req.max_tokens,
                "num_ctx": settings.ollama_num_ctx,
            },
            "keep_alive": "15m",
        }
        if req.json_mode:
            payload["format"] = "json"
        return payload

    async def health(self) -> bool:
        try:
            async with httpx.AsyncClient(timeout=3) as c:
                r = await c.get(f"{self.base_url}/api/tags")
                return r.status_code == 200
        except httpx.HTTPError:
            return False

    async def list_models(self) -> list[str]:
        async with httpx.AsyncClient(timeout=5) as c:
            r = await c.get(f"{self.base_url}/api/tags")
            _raise_for(r, self.name)
            return [m["name"] for m in r.json().get("models", [])]

    async def complete(self, req: LLMRequest, model: str) -> LLMResponse:
        t0 = time.perf_counter()
        try:
            async with httpx.AsyncClient(timeout=settings.ollama_timeout_s) as c:
                r = await c.post(f"{self.base_url}/api/chat", json=self._payload(req, model, False))
        except httpx.HTTPError as e:
            raise LLMError(f"ollama unreachable: {e}") from e
        _raise_for(r, self.name)
        data = r.json()
        return LLMResponse(
            text=data.get("message", {}).get("content", ""),
            provider=self.name,
            model=model,
            usage=Usage(data.get("prompt_eval_count", 0), data.get("eval_count", 0)),
            latency_ms=int((time.perf_counter() - t0) * 1000),
        )

    async def stream(self, req: LLMRequest, model: str, result: StreamResult) -> AsyncIterator[str]:
        try:
            async with httpx.AsyncClient(timeout=settings.ollama_timeout_s) as c:
                async with c.stream(
                    "POST", f"{self.base_url}/api/chat", json=self._payload(req, model, True)
                ) as r:
                    if r.status_code >= 400:
                        await r.aread()
                        _raise_for(r, self.name)
                    async for line in r.aiter_lines():
                        if not line.strip():
                            continue
                        data = json.loads(line)
                        chunk = data.get("message", {}).get("content", "")
                        if chunk:
                            result.text_parts.append(chunk)
                            yield chunk
                        if data.get("done"):
                            result.usage = Usage(data.get("prompt_eval_count", 0), data.get("eval_count", 0))
        except httpx.HTTPError as e:
            raise LLMError(f"ollama stream failed: {e}") from e


class OpenAICompatibleProvider(LLMProvider):
    """OpenAI Chat Completions API; also used for any OpenAI-compatible server."""

    def __init__(self, name: str, base_url: str | None, api_key: str | None, models: dict[Tier, str],
                 is_local: bool = False):
        self.name = name
        self.base_url = (base_url or "").rstrip("/")
        self.api_key = api_key
        self.models = models
        self.is_local = is_local

    def configured(self) -> bool:
        return bool(self.base_url and self.api_key and self.models)

    def model_for(self, tier: Tier) -> str | None:
        return self.models.get(tier)

    def _headers(self) -> dict:
        return {"Authorization": f"Bearer {self.api_key}"}

    def _payload(self, req: LLMRequest, model: str, stream: bool) -> dict:
        p: dict = {
            "model": model,
            "messages": [{"role": m.role, "content": m.content} for m in req.messages],
            "temperature": req.temperature,
            "max_tokens": req.max_tokens,
            "stream": stream,
        }
        if req.json_mode:
            p["response_format"] = {"type": "json_object"}
        if stream:
            p["stream_options"] = {"include_usage": True}
        return p

    async def complete(self, req: LLMRequest, model: str) -> LLMResponse:
        t0 = time.perf_counter()
        try:
            async with httpx.AsyncClient(timeout=180) as c:
                r = await c.post(f"{self.base_url}/chat/completions", headers=self._headers(),
                                 json=self._payload(req, model, False))
        except httpx.HTTPError as e:
            raise LLMError(f"{self.name} unreachable: {e}") from e
        _raise_for(r, self.name)
        data = r.json()
        u = data.get("usage") or {}
        return LLMResponse(
            text=data["choices"][0]["message"].get("content") or "",
            provider=self.name, model=model,
            retry_after=_cooldown(r),
            usage=Usage(u.get("prompt_tokens", 0), u.get("completion_tokens", 0)),
            latency_ms=int((time.perf_counter() - t0) * 1000),
        )

    async def stream(self, req: LLMRequest, model: str, result: StreamResult) -> AsyncIterator[str]:
        try:
            async with httpx.AsyncClient(timeout=180) as c:
                async with c.stream("POST", f"{self.base_url}/chat/completions", headers=self._headers(),
                                    json=self._payload(req, model, True)) as r:
                    if r.status_code >= 400:
                        await r.aread()
                        _raise_for(r, self.name)
                    async for line in r.aiter_lines():
                        if not line.startswith("data:"):
                            continue
                        body = line[5:].strip()
                        if body == "[DONE]":
                            break
                        data = json.loads(body)
                        if data.get("usage"):
                            u = data["usage"]
                            result.usage = Usage(u.get("prompt_tokens", 0), u.get("completion_tokens", 0))
                        for ch in data.get("choices", []):
                            chunk = (ch.get("delta") or {}).get("content")
                            if chunk:
                                result.text_parts.append(chunk)
                                yield chunk
        except httpx.HTTPError as e:
            raise LLMError(f"{self.name} stream failed: {e}") from e


class AnthropicProvider(LLMProvider):
    name = "anthropic"
    base_url = "https://api.anthropic.com/v1"

    def __init__(self):
        self.api_key = settings.anthropic_api_key
        self.models = _tier_models(settings.anthropic_models)

    def configured(self) -> bool:
        return bool(self.api_key)

    def model_for(self, tier: Tier) -> str | None:
        return self.models.get(tier)

    def _payload(self, req: LLMRequest, model: str, stream: bool) -> dict:
        system = "\n\n".join(m.content for m in req.messages if m.role == "system")
        if req.json_mode:
            system += "\n\nRespond with a single valid JSON value and nothing else."
        return {
            "model": model,
            "system": system,
            "messages": [{"role": m.role, "content": m.content} for m in req.messages if m.role != "system"],
            "max_tokens": req.max_tokens,
            "temperature": req.temperature,
            "stream": stream,
        }

    def _headers(self) -> dict:
        return {"x-api-key": self.api_key or "", "anthropic-version": "2023-06-01"}

    async def complete(self, req: LLMRequest, model: str) -> LLMResponse:
        t0 = time.perf_counter()
        try:
            async with httpx.AsyncClient(timeout=180) as c:
                r = await c.post(f"{self.base_url}/messages", headers=self._headers(),
                                 json=self._payload(req, model, False))
        except httpx.HTTPError as e:
            raise LLMError(f"anthropic unreachable: {e}") from e
        _raise_for(r, self.name)
        data = r.json()
        text = "".join(b.get("text", "") for b in data.get("content", []) if b.get("type") == "text")
        u = data.get("usage") or {}
        return LLMResponse(text=text, provider=self.name, model=model,
                           usage=Usage(u.get("input_tokens", 0), u.get("output_tokens", 0)),
                           latency_ms=int((time.perf_counter() - t0) * 1000))

    async def stream(self, req: LLMRequest, model: str, result: StreamResult) -> AsyncIterator[str]:
        try:
            async with httpx.AsyncClient(timeout=180) as c:
                async with c.stream("POST", f"{self.base_url}/messages", headers=self._headers(),
                                    json=self._payload(req, model, True)) as r:
                    if r.status_code >= 400:
                        await r.aread()
                        _raise_for(r, self.name)
                    async for line in r.aiter_lines():
                        if not line.startswith("data:"):
                            continue
                        data = json.loads(line[5:].strip())
                        t = data.get("type")
                        if t == "message_start":
                            result.usage.prompt_tokens = data["message"]["usage"].get("input_tokens", 0)
                        elif t == "content_block_delta":
                            chunk = data.get("delta", {}).get("text", "")
                            if chunk:
                                result.text_parts.append(chunk)
                                yield chunk
                        elif t == "message_delta":
                            result.usage.completion_tokens = data.get("usage", {}).get("output_tokens", 0)
        except httpx.HTTPError as e:
            raise LLMError(f"anthropic stream failed: {e}") from e


class GeminiProvider(LLMProvider):
    name = "gemini"
    base_url = "https://generativelanguage.googleapis.com/v1beta"

    def __init__(self):
        self.api_key = settings.gemini_api_key
        self.models = _tier_models(settings.gemini_models)

    def configured(self) -> bool:
        return bool(self.api_key)

    def model_for(self, tier: Tier) -> str | None:
        return self.models.get(tier)

    def _payload(self, req: LLMRequest) -> dict:
        system = "\n\n".join(m.content for m in req.messages if m.role == "system")
        contents = [
            {"role": "model" if m.role == "assistant" else "user", "parts": [{"text": m.content}]}
            for m in req.messages if m.role != "system"
        ]
        cfg: dict = {"temperature": req.temperature, "maxOutputTokens": req.max_tokens}
        if req.json_mode:
            cfg["responseMimeType"] = "application/json"
        p: dict = {"contents": contents, "generationConfig": cfg}
        if system:
            p["systemInstruction"] = {"parts": [{"text": system}]}
        return p

    @staticmethod
    def _extract(data: dict) -> tuple[str, Usage | None]:
        text = ""
        for cand in data.get("candidates", [])[:1]:
            text = "".join(p.get("text", "") for p in cand.get("content", {}).get("parts", []))
        um = data.get("usageMetadata")
        usage = Usage(um.get("promptTokenCount", 0), um.get("candidatesTokenCount", 0)) if um else None
        return text, usage

    async def complete(self, req: LLMRequest, model: str) -> LLMResponse:
        t0 = time.perf_counter()
        try:
            async with httpx.AsyncClient(timeout=180) as c:
                r = await c.post(f"{self.base_url}/models/{model}:generateContent",
                                 headers={"x-goog-api-key": self.api_key or ""}, json=self._payload(req))
        except httpx.HTTPError as e:
            raise LLMError(f"gemini unreachable: {e}") from e
        _raise_for(r, self.name)
        text, usage = self._extract(r.json())
        return LLMResponse(text=text, provider=self.name, model=model, usage=usage or Usage(),
                           latency_ms=int((time.perf_counter() - t0) * 1000))

    async def stream(self, req: LLMRequest, model: str, result: StreamResult) -> AsyncIterator[str]:
        url = f"{self.base_url}/models/{model}:streamGenerateContent?alt=sse"
        try:
            async with httpx.AsyncClient(timeout=180) as c:
                async with c.stream("POST", url, headers={"x-goog-api-key": self.api_key or ""},
                                    json=self._payload(req)) as r:
                    if r.status_code >= 400:
                        await r.aread()
                        _raise_for(r, self.name)
                    async for line in r.aiter_lines():
                        if not line.startswith("data:"):
                            continue
                        text, usage = self._extract(json.loads(line[5:].strip()))
                        if usage:
                            result.usage = usage
                        if text:
                            result.text_parts.append(text)
                            yield text
        except httpx.HTTPError as e:
            raise LLMError(f"gemini stream failed: {e}") from e


def build_providers() -> dict[str, LLMProvider]:
    providers: dict[str, LLMProvider] = {
        "ollama": OllamaProvider(),
        "openai": OpenAICompatibleProvider(
            "openai", settings.openai_base_url, settings.openai_api_key, _tier_models(settings.openai_models)
        ),
        "anthropic": AnthropicProvider(),
        "gemini": GeminiProvider(),
    }
    if settings.compat_base_url and settings.compat_model:
        providers["compat"] = OpenAICompatibleProvider(
            "compat", settings.compat_base_url, settings.compat_api_key or "none",
            _tier_models(settings.compat_model),
        )
    if settings.groq_llm_base_url and settings.groq_llm_model and settings.groq_llm_api_key:
        providers["groq"] = OpenAICompatibleProvider(
            "groq",
            settings.groq_llm_base_url,
            settings.groq_llm_api_key,
            _tier_models(f"{settings.groq_llm_model},{settings.groq_llm_model},{settings.groq_llm_model}"),
        )
    return providers
