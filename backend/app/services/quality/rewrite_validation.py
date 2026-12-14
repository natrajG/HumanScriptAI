"""Multi-model quality review of rewritten paper sections (quality/integrity, not AI-detector evasion)."""

from __future__ import annotations

import asyncio
import uuid
from statistics import mean

from app.core.config import settings
from app.core.logging import get_logger
from app.services.llm.router import get_router

log = get_logger(__name__)

SCORE_KEYS = ("clarity", "flow", "academic_tone", "meaning_preserved", "citation_integrity")
RETRY_DELAY_S = 12.0

REVIEWER_SYSTEM = (
    "You are an independent academic editor reviewing a rewritten section of a research paper against its "
    "original. Judge writing quality and faithfulness only; never suggest AI-detector evasion tricks. "
    "Return strict JSON: {\"score_overall\":0-100,\"scores\":{\"clarity\":0-100,\"flow\":0-100,"
    "\"academic_tone\":0-100,\"meaning_preserved\":0-100,\"citation_integrity\":0-100},"
    "\"verdict\":\"pass|needs_improvement\",\"issues\":[\"...\"],\"suggestions\":[\"...\"]}. "
    "meaning_preserved: same claims, results and numbers as the original, nothing added or removed. "
    "citation_integrity: every citation marker kept and attached to the same claim. "
    "Keep issues and suggestions short (max 3 each)."
)


def reviewer_providers(paid_allowed: bool) -> list[str]:
    """Paid models review in parallel when allowed (fast, different model families); otherwise local only."""
    if not settings.multi_model_validation_enabled:
        return []
    router = get_router()
    names = ["openai", "groq", "anthropic", "gemini", "compat"] if paid_allowed else ["ollama"]
    out = [n for n in names if (p := router.providers.get(n)) and p.configured()]
    if paid_allowed and not out and (p := router.providers.get("ollama")) and p.configured():
        out = ["ollama"]
    return out[: max(1, settings.multi_model_validation_max_models)]


def _clamp(v) -> int:
    try:
        return max(0, min(100, int(round(float(v)))))
    except (TypeError, ValueError):
        return 0


async def review_section(sessionmaker, user_id: uuid.UUID, heading: str, original: str, rewritten: str,
                         providers: list[str]) -> dict:
    from app.services.ai import AIContext, complete_json_with_provider

    user = (f"Section: {heading}\n\nORIGINAL:\n\"\"\"\n{original[:9000]}\n\"\"\"\n\n"
            f"REWRITTEN:\n\"\"\"\n{rewritten[:9000]}\n\"\"\"")

    async def run_one(name: str) -> dict:
        res = await _review_once(name)
        if "error" in res and ("429" in res["error"] or "json" in res["error"].lower()):
            await asyncio.sleep(RETRY_DELAY_S)
            res = await _review_once(name)
        return res

    async def _review_once(name: str) -> dict:
        # Each reviewer gets its own session: AsyncSession is not safe for concurrent use.
        async with sessionmaker() as db:
            ctx = AIContext(user_id=user_id, project_id=None, agent="academic_quality_reviewer",
                            task=f"rewrite_validation_{name}", contribution_type="reviewed", allow_paid=True)
            try:
                data, entry = await complete_json_with_provider(db, ctx, REVIEWER_SYSTEM, user, provider_name=name,
                                                                max_tokens=700, temperature=0.1)
                await db.commit()
                if not isinstance(data, dict):
                    raise ValueError("reviewer did not return a JSON object")
                scores = data.get("scores") if isinstance(data.get("scores"), dict) else {}
                return {
                    "provider": name, "model": entry.model, "score": _clamp(data.get("score_overall")),
                    "scores": {k: _clamp(scores.get(k)) for k in SCORE_KEYS},
                    "verdict": "pass" if data.get("verdict") == "pass" else "needs_improvement",
                    "issues": [str(x)[:240] for x in (data.get("issues") or [])[:3] if x],
                    "suggestions": [str(x)[:240] for x in (data.get("suggestions") or [])[:3] if x],
                }
            except Exception as e:  # noqa: BLE001
                log.warning("rewrite_validation_failed", provider=name, error=str(e)[:300])
                return {"provider": name, "error": str(e)[:200]}

    results = await asyncio.gather(*(run_one(p) for p in providers))
    ok = [r for r in results if "error" not in r]
    if not ok:
        return {"status": "unavailable", "reviewers": results}
    avg = int(round(mean(r["score"] for r in ok)))
    pass_votes = sum(r["verdict"] == "pass" for r in ok)
    threshold = settings.multi_model_validation_min_score
    return {
        "status": "ok",
        "score": avg,
        "scores": {k: int(round(mean(r["scores"][k] for r in ok))) for k in SCORE_KEYS},
        "passed": avg >= threshold and pass_votes * 2 >= len(ok),
        "pass_votes": pass_votes,
        "threshold": threshold,
        "reviewers": results,
    }


def summarize(sections: list[dict]) -> dict | None:
    checked = [s["quality"] for s in sections if (s.get("quality") or {}).get("status") == "ok"]
    if not checked:
        return None
    return {
        "score": int(round(mean(q["score"] for q in checked))),
        "sections_checked": len(checked),
        "sections_passed": sum(q["passed"] for q in checked),
        "models": sorted({f"{r['provider']}:{r['model']}" for q in checked for r in q["reviewers"]
                          if "error" not in r}),
        "threshold": settings.multi_model_validation_min_score,
    }
