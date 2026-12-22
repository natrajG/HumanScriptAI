"""AI gateway: routes LLM calls, enforces quota, and records every call for transparency & cost."""

from __future__ import annotations

import time
import uuid
from collections.abc import AsyncIterator
from dataclasses import dataclass

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.logging import get_logger
from app.core.metrics import LLM_CALLS, LLM_LATENCY, LLM_TOKENS
from app.models import AIGenerationLog, Subscription
from app.services.llm.base import LLMError, LLMRequest, LLMResponse, Message, ProviderRateLimit, StreamResult
from app.services.llm.router import estimate_cost, get_router

log = get_logger(__name__)


@dataclass
class AIContext:
    user_id: uuid.UUID | None
    project_id: uuid.UUID | None
    agent: str
    task: str
    section_id: uuid.UUID | None = None
    contribution_type: str = "suggested"
    allow_paid: bool = False


async def _paid_allowed(db: AsyncSession, ctx: AIContext) -> bool:
    if not ctx.allow_paid or ctx.user_id is None:
        return False
    sub = await db.scalar(select(Subscription).where(Subscription.user_id == ctx.user_id))
    if sub is None:
        return False
    return sub.status in ("active", "trialing") and sub.paid_tokens_used < sub.monthly_token_quota


async def _record(db: AsyncSession, ctx: AIContext, *, provider: str, model: str, prompt_tokens: int,
                  completion_tokens: int, cost: float, latency_ms: int, status: str,
                  error: str | None = None) -> AIGenerationLog:
    entry = AIGenerationLog(
        user_id=ctx.user_id, project_id=ctx.project_id, section_id=ctx.section_id, agent=ctx.agent,
        task=ctx.task, provider=provider, model=model, prompt_tokens=prompt_tokens,
        completion_tokens=completion_tokens, cost_usd=cost, latency_ms=latency_ms, status=status,
        error=error, contribution_type=ctx.contribution_type,
    )
    db.add(entry)
    if ctx.user_id is not None and status == "success":
        total = prompt_tokens + completion_tokens
        is_local = cost == 0 and provider == "ollama"
        values = (
            {"local_tokens_used": Subscription.local_tokens_used + total}
            if is_local
            else {"paid_tokens_used": Subscription.paid_tokens_used + total,
                  "cost_usd_period": Subscription.cost_usd_period + cost}
        )
        await db.execute(update(Subscription).where(Subscription.user_id == ctx.user_id).values(**values))
    await db.flush()
    LLM_CALLS.labels(provider=provider, status=status, agent=ctx.agent).inc()
    LLM_TOKENS.labels(provider=provider, kind="prompt").inc(prompt_tokens)
    LLM_TOKENS.labels(provider=provider, kind="completion").inc(completion_tokens)
    LLM_LATENCY.labels(provider=provider).observe(latency_ms / 1000)
    return entry


async def complete(db: AsyncSession, ctx: AIContext, req: LLMRequest) -> tuple[LLMResponse, AIGenerationLog]:
    allow_paid = await _paid_allowed(db, ctx)
    t0 = time.perf_counter()
    try:
        resp = await get_router().complete(req, allow_paid=allow_paid)
    except LLMError as e:
        await _record(db, ctx, provider="none", model="none", prompt_tokens=0, completion_tokens=0, cost=0,
                      latency_ms=int((time.perf_counter() - t0) * 1000), status="error", error=str(e)[:1000])
        await db.commit()
        raise
    entry = await _record(db, ctx, provider=resp.provider, model=resp.model,
                          prompt_tokens=resp.usage.prompt_tokens, completion_tokens=resp.usage.completion_tokens,
                          cost=resp.cost_usd, latency_ms=resp.latency_ms, status="success")
    return resp, entry


async def complete_json(db: AsyncSession, ctx: AIContext, system: str, user: str, *, tier="standard",
                        max_tokens: int = 2048, temperature: float = 0.2) -> tuple[dict | list, AIGenerationLog]:
    req = LLMRequest(
        messages=[Message("system", system), Message("user", user)],
        tier=tier, json_mode=True, max_tokens=max_tokens, temperature=temperature, task=ctx.task,
    )
    resp, entry = await complete(db, ctx, req)
    return resp.json(), entry


async def complete_json_with_provider(
    db: AsyncSession,
    ctx: AIContext,
    system: str,
    user: str,
    *,
    provider_name: str,
    tier: str = "standard",
    max_tokens: int = 1200,
    temperature: float = 0.1,
) -> tuple[dict | list, AIGenerationLog]:
    allow_paid = await _paid_allowed(db, ctx)
    router = get_router()
    editorial = ctx.task.startswith("rewrite_validation")
    provider = router.editorial_provider(provider_name) if editorial else router.providers.get(provider_name)
    if provider is None or not provider.configured():
        raise LLMError(f"Provider {provider_name} is not configured", retryable=False)
    if not provider.is_local and not allow_paid:
        raise LLMError(f"Paid provider {provider_name} is not allowed for this project", retryable=False)
    model = provider.model_for(tier) or provider.model_for("standard")
    if not model:
        raise LLMError(f"Provider {provider_name} has no model for tier {tier}", retryable=False)
    req = LLMRequest(
        messages=[Message("system", system), Message("user", user)],
        tier=tier, json_mode=True, max_tokens=max_tokens, temperature=temperature, task=ctx.task,
    )
    if editorial:
        from app.core.config import settings
        from app.services.cache import get_redis
        from app.services.llm.router import editorial_call

        if provider_name not in router.rewrite_providers(tier, allow_paid, review=True):
            raise LLMError("Reviewer is not eligible", retryable=False)
        if tier == "standard" and provider_name != settings.llm_provider and settings.llm_validation_model:
            model = settings.llm_validation_model
        redis = get_redis()
        key = f"rewrite:review_limit:{provider_name}:{model}"
        remaining = await redis.ttl(key)
        if remaining > 0:
            raise ProviderRateLimit(remaining)
    t0 = time.perf_counter()
    try:
        if editorial:
            try:
                resp = await editorial_call(provider, req, model)
            except ProviderRateLimit as exc:
                await redis.set(key, "1", ex=exc.retry_after)
                raise
            if resp.retry_after:
                await redis.set(key, "1", ex=resp.retry_after)
        else:
            resp = await provider.complete(req, model)
        if req.json_mode:
            resp.json()
    except LLMError as e:
        await _record(
            db, ctx, provider=provider_name, model=model, prompt_tokens=0, completion_tokens=0, cost=0,
            latency_ms=int((time.perf_counter() - t0) * 1000), status="error", error=str(e)[:1000],
        )
        await db.commit()
        raise
    cost = estimate_cost(provider, model, resp.usage.prompt_tokens, resp.usage.completion_tokens)
    entry = await _record(
        db, ctx, provider=provider_name, model=model, prompt_tokens=resp.usage.prompt_tokens,
        completion_tokens=resp.usage.completion_tokens, cost=cost, latency_ms=resp.latency_ms, status="success",
    )
    return resp.json(), entry


class StreamSession:
    """Async iterator over tokens; after exhaustion `.log` holds the AIGenerationLog entry."""

    def __init__(self, db: AsyncSession, ctx: AIContext, req: LLMRequest):
        self.db, self.ctx, self.req = db, ctx, req
        self.log: AIGenerationLog | None = None
        self.text = ""

    async def __aiter__(self) -> AsyncIterator[str]:
        allow_paid = await _paid_allowed(self.db, self.ctx)
        holder: list[StreamResult] = []
        t0 = time.perf_counter()
        try:
            async for chunk in get_router().stream(self.req, allow_paid=allow_paid, result_holder=holder):
                self.text += chunk
                yield chunk
        except LLMError as e:
            await _record(self.db, self.ctx, provider="none", model="none", prompt_tokens=0,
                          completion_tokens=0, cost=0, latency_ms=int((time.perf_counter() - t0) * 1000),
                          status="error", error=str(e)[:1000])
            await self.db.commit()
            raise
        res = holder[0]
        router = get_router()
        provider = router.providers.get(res.provider)
        cost = estimate_cost(provider, res.model, res.usage.prompt_tokens, res.usage.completion_tokens) \
            if provider else 0.0
        self.log = await _record(
            self.db, self.ctx, provider=res.provider, model=res.model, prompt_tokens=res.usage.prompt_tokens,
            completion_tokens=res.usage.completion_tokens, cost=cost,
            latency_ms=int((time.perf_counter() - t0) * 1000), status="success",
        )
