"""Cost/quality/latency-aware model routing with fallback, retries and cost accounting."""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator
from dataclasses import dataclass

from app.core.config import settings
from app.core.logging import get_logger
from app.services.llm.base import LLMError, LLMProvider, LLMRequest, LLMResponse, ProviderRateLimit, StreamResult, Tier
from app.services.llm.providers import OpenAICompatibleProvider, build_providers

log = get_logger(__name__)

_PAID_ORDER = ("openai", "groq", "anthropic", "gemini", "compat")
REWRITE_PROVIDERS = ("openai", "groq")
REVIEW_PROVIDERS = ("groq", "openai")


async def editorial_call(provider: LLMProvider, req: LLMRequest, model: str) -> LLMResponse:
    req.max_tokens = min(req.max_tokens, settings.llm_max_tokens)
    try:
        return await asyncio.wait_for(provider.complete(req, model), timeout=settings.llm_timeout)
    except TimeoutError as exc:
        raise LLMError("Editorial provider timeout") from exc
    except ProviderRateLimit:
        raise
    except LLMError as exc:
        raise LLMError("Editorial provider request failed", retryable=exc.retryable) from None
    except (KeyError, IndexError, TypeError, ValueError) as exc:
        raise LLMError("Invalid editorial provider response", retryable=False) from exc


def _parse_pricing(spec: str) -> dict[str, tuple[float, float]]:
    out: dict[str, tuple[float, float]] = {}
    for item in spec.split(";"):
        if "=" not in item:
            continue
        model, prices = item.split("=", 1)
        try:
            inp, outp = (float(x) for x in prices.split("/"))
        except ValueError:
            continue
        out[model.strip()] = (inp, outp)
    return out


PRICING = _parse_pricing(settings.model_pricing)


def estimate_cost(provider: LLMProvider, model: str, prompt_tokens: int, completion_tokens: int) -> float:
    if provider.is_local:
        return 0.0
    if model not in PRICING:
        log.warning("provider_pricing_unavailable", provider=provider.name, model=model)
        # Existing billing columns are non-null. Never infer a charge without a price.
        return 0.0
    inp, outp = PRICING[model]
    return round((prompt_tokens * inp + completion_tokens * outp) / 1_000_000, 6)


@dataclass
class Candidate:
    provider: LLMProvider
    model: str


class ModelRouter:
    def __init__(self, providers: dict[str, LLMProvider] | None = None):
        self.providers = providers if providers is not None else build_providers()
        self.editorial: dict[str, LLMProvider] | None = None
        if providers is None and (settings.llm_base_url or settings.llm_api_key or settings.llm_model):
            name = settings.llm_provider
            base = self.providers.get(name)
            url = settings.llm_base_url or (settings.groq_llm_base_url if name == "groq" else settings.openai_base_url)
            key = settings.llm_api_key
            if not key and not settings.llm_base_url:
                key = settings.groq_llm_api_key if name == "groq" else settings.openai_api_key
            models = getattr(base, "models", {})
            model = settings.llm_model or (settings.groq_llm_model if name == "groq" else None)
            if model:
                models = dict.fromkeys(("light", "standard", "heavy"), model)
            if not url or not key or not models:
                raise ValueError("Incomplete editorial configuration: check base URL, API key and model")
            self.editorial = {**self.providers, name: OpenAICompatibleProvider(name, url, key, models)}

    def editorial_provider(self, name: str) -> LLMProvider | None:
        return (self.editorial or self.providers).get(name)

    def rewrite_providers(self, tier: Tier, allow_paid: bool, *, review: bool = False) -> list[str]:
        if not allow_paid or settings.llm_routing_policy == "local_only":
            return []
        order = REVIEW_PROVIDERS if review else REWRITE_PROVIDERS
        if settings.llm_provider == "groq":
            order = order[::-1]
        return [name for name in order
                if (p := self.editorial_provider(name)) and not p.is_local and p.configured() and p.model_for(tier)]

    def candidates(self, tier: Tier, allow_paid: bool, prefer_paid: bool = False, *, task: str = "") -> list[Candidate]:
        if task in ("paper_rewrite", "rewrite_analysis", "rewrite_structure") or task.startswith("rewrite_validation"):
            if not allow_paid:
                raise LLMError("Rewrite Paper requires an active account with paid tokens remaining.", retryable=False)
            names = self.rewrite_providers(tier, allow_paid, review=task.startswith("rewrite_validation"))
            if not names:
                raise LLMError("Rewrite Paper requires OpenAI or Groq. Neither is available.", retryable=False)
            override = {"paper_rewrite": settings.llm_language_model, "rewrite_analysis": settings.llm_analysis_model,
                        "rewrite_structure": settings.llm_structure_model}.get(task)
            return [Candidate(provider, override if override and name == settings.llm_provider else model)
                    for name in names if (provider := self.editorial_provider(name))
                    and (model := provider.model_for(tier))]
        local: list[Candidate] = []
        for name in ("ollama",):
            p = self.providers.get(name)
            if p and p.configured() and (m := p.model_for(tier)):
                local.append(Candidate(p, m))
        paid: list[Candidate] = []
        if allow_paid and settings.llm_routing_policy != "local_only":
            for name in _PAID_ORDER:
                p = self.providers.get(name)
                if p and p.configured() and (m := p.model_for(tier)):
                    paid.append(Candidate(p, m))
        if (settings.llm_routing_policy == "quality_first" and tier == "heavy") or (prefer_paid and paid):
            ordered = paid + local
        elif settings.llm_allow_paid_fallback or settings.llm_routing_policy == "quality_first":
            ordered = local + paid
        else:
            ordered = local or paid
        if not ordered:
            raise LLMError("No LLM provider configured", retryable=False)
        return ordered

    async def complete(self, req: LLMRequest, *, allow_paid: bool = False) -> LLMResponse:
        last: Exception | None = None
        for cand in self.candidates(req.tier, allow_paid, req.prefer_paid, task=req.task):
            for attempt in range(settings.llm_max_retries + 1):
                try:
                    if req.task in ("paper_rewrite", "rewrite_analysis", "rewrite_structure"):
                        resp = await editorial_call(cand.provider, req, cand.model)
                    else:
                        resp = await cand.provider.complete(req, cand.model)
                    if req.task == "paper_rewrite" and not resp.text.strip():
                        raise LLMError("Empty rewrite response", retryable=False)
                    if req.json_mode:
                        resp.json()  # validate; raises LLMError (retryable) if malformed
                    resp.cost_usd = estimate_cost(cand.provider, cand.model, resp.usage.prompt_tokens,
                                                  resp.usage.completion_tokens)
                    return resp
                except LLMError as e:
                    last = e
                    log.warning("llm_call_failed", provider=cand.provider.name, model=cand.model,
                                attempt=attempt, error=str(e)[:200])
                    if not e.retryable:
                        break
                    if attempt < settings.llm_max_retries:
                        await asyncio.sleep(min(2**attempt, 8))
        raise LLMError(f"All LLM candidates failed: {last}", retryable=False)

    async def stream(self, req: LLMRequest, *, allow_paid: bool = False,
                     result_holder: list[StreamResult] | None = None) -> AsyncIterator[str]:
        """Streams tokens. Falls back to the next candidate only if nothing was emitted yet."""
        last: Exception | None = None
        for cand in self.candidates(req.tier, allow_paid, req.prefer_paid, task=req.task):
            result = StreamResult(cand.provider.name, cand.model)
            emitted = False
            try:
                async for chunk in cand.provider.stream(req, cand.model, result):
                    emitted = True
                    yield chunk
                if result_holder is not None:
                    result_holder.append(result)
                return
            except LLMError as e:
                last = e
                log.warning("llm_stream_failed", provider=cand.provider.name, error=str(e)[:200])
                if emitted:
                    raise
        raise LLMError(f"All LLM candidates failed: {last}", retryable=False)

    async def status(self) -> list[dict]:
        out = []
        for name, p in self.providers.items():
            healthy = await p.health() if p.configured() else False
            out.append({
                "provider": name, "configured": p.configured(), "healthy": healthy, "local": p.is_local,
                "models": {t: p.model_for(t) for t in ("light", "standard", "heavy")} if p.configured() else {},
            })
        return out


_router: ModelRouter | None = None


def get_router() -> ModelRouter:
    global _router
    if _router is None:
        _router = ModelRouter()
    return _router


def set_router(router: ModelRouter | None) -> None:
    """Used by tests and worker bootstrap."""
    global _router
    _router = router
