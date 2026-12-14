"""Multi-model draft validation (quality/integrity), not AI-detector evasion."""

from __future__ import annotations

import asyncio
from statistics import mean

from app.agents import prompts
from app.agents.runtime import Deps
from app.core.config import settings
from app.core.logging import get_logger
from app.models import ResearchSection
from app.services.ai import complete_json_with_provider
from app.services.llm.base import LLMError
from app.services.llm.router import get_router

log = get_logger(__name__)

VALIDATOR_SYSTEM = (
    "You are an academic quality reviewer. Evaluate writing quality and research integrity only. "
    "Never suggest AI-detector evasion tricks. Return strict JSON with this shape: "
    '{"score_overall":0-100,"scores":{"clarity":0-100,"coherence":0-100,"academic_tone":0-100,'
    '"evidence_alignment":0-100,"originality_of_reasoning":0-100},'
    '"verdict":"pass|needs_improvement","major_issues":[{"category":"...","message":"..."}],'
    '"improvements":["..."],"confidence":0-1}.'
)


def _providers_for_validation() -> list[str]:
    router = get_router()
    ordered = ["ollama", "openai", "groq", "anthropic", "gemini", "compat"]
    out = []
    for name in ordered:
        p = router.providers.get(name)
        if p and p.configured():
            out.append(name)
    if not settings.multi_model_validation_enabled:
        return []
    return out[: max(1, settings.multi_model_validation_max_models)]


async def validate_with_multiple_models(d: Deps, section: ResearchSection, text: str) -> dict:
    providers = _providers_for_validation()
    if not providers:
        return {"enabled": False, "reason": "No configured providers for validation"}

    user = (
        f"{prompts.voice_instructions(d.project.voice_profile)}\n\n"
        f"Section: {section.title}\n"
        "Assess this draft for natural academic writing quality and integrity. Focus on:\n"
        "1) clarity and coherence,\n2) academic tone,\n3) evidence alignment (no unsupported claims),\n"
        "4) originality of reasoning (not generic filler),\n5) terminology consistency.\n\n"
        f"DRAFT:\n\"\"\"\n{text[:18000]}\n\"\"\""
    )

    async def run_one(provider_name: str):
        try:
            data, entry = await complete_json_with_provider(
                d.db,
                d.ctx("academic_quality_reviewer", f"multi_model_validation_{provider_name}", section_id=section.id,
                      contribution="reviewed"),
                VALIDATOR_SYSTEM,
                user,
                provider_name=provider_name,
                tier="standard",
                max_tokens=1200,
                temperature=0.1,
            )
            if not isinstance(data, dict):
                raise LLMError("Validation response is not a JSON object", retryable=False)
            return {
                "provider": provider_name,
                "model": entry.model,
                "score_overall": int(data.get("score_overall", 0)),
                "scores": data.get("scores", {}),
                "verdict": data.get("verdict", "needs_improvement"),
                "major_issues": data.get("major_issues", []),
                "improvements": data.get("improvements", []),
                "confidence": float(data.get("confidence", 0)),
            }
        except Exception as e:  # noqa: BLE001
            log.warning("multi_model_validation_failed", provider=provider_name, error=str(e)[:300])
            return {"provider": provider_name, "error": str(e)}

    results = await asyncio.gather(*(run_one(p) for p in providers))
    ok = [r for r in results if "error" not in r]
    if not ok:
        await d.db.commit()
        return {"enabled": True, "providers": results, "status": "unavailable"}

    avg_score = int(round(mean([max(0, min(100, r.get("score_overall", 0))) for r in ok])))
    pass_votes = sum(1 for r in ok if r.get("verdict") == "pass")
    issues = []
    for r in ok:
        for it in r.get("major_issues", [])[:5]:
            if isinstance(it, dict):
                issues.append({"provider": r["provider"], "category": it.get("category"), "message": it.get("message")})
    improvements = []
    for r in ok:
        for x in r.get("improvements", [])[:3]:
            if isinstance(x, str) and x.strip():
                improvements.append(f"[{r['provider']}] {x.strip()}")
    await d.db.commit()
    gate = avg_score >= settings.multi_model_validation_min_score and pass_votes >= max(1, len(ok) // 2)
    return {
        "enabled": True,
        "status": "ok",
        "gate_passed": gate,
        "avg_score": avg_score,
        "pass_votes": pass_votes,
        "models_checked": len(ok),
        "threshold": settings.multi_model_validation_min_score,
        "issues": issues[:12],
        "improvements": improvements[:12],
        "providers": results,
    }
