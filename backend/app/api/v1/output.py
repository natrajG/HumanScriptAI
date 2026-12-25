import asyncio
import uuid
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import Response
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession

from app.agents.coverage import questions_hash, snapshot, stale_sections
from app.core.config import settings
from app.core.db import get_db
from app.core.deps import audit, current_user, load_project, require_admin
from app.models import (
    AgentRun,
    AIGenerationLog,
    BillingPayment,
    DocumentExport,
    EvidenceClaim,
    PricingPlan,
    Reference,
    ResearchProject,
    ResearchSection,
    Subscription,
    User,
    WritingReview,
)
from app.schemas.api import (
    ExportCreate,
    ExportOut,
    PricingPlanOut,
    PricingPlanUpsert,
    RazorpayOrderIn,
    RazorpayOrderOut,
    RazorpayVerifyIn,
    ReviewOut,
)
from app.services import storage
from app.services.dispatch import get_dispatcher
from app.services.export.exporters import EXPORTERS
from app.services.export.templates import TEMPLATES, get_template
from app.services.handoff import FreezeRequest, PackageOptions, load_snapshot, prepare_package
from app.services.jobs import ai_disclosure_text, build_paper_doc
from app.services.llm.router import get_router
from app.services.payments.fx import get_usd_to_inr_rate
from app.services.payments.razorpay import create_order, new_receipt, verify_signature
from app.services.payments.razorpay import is_configured as razorpay_configured
from app.services.submission import submission_checklist

router = APIRouter(tags=["output"])

DEFAULT_PRICING = [
    dict(plan_key="free", name="Free", description="Starter access for testing", currency="USD",
         monthly_price_usd=0, yearly_price_usd=0, monthly_word_limit=5000, per_input_word_limit=1000,
         features=["Core editor", "Research projects", "Community support"], is_active=True, sort_order=0),
    dict(plan_key="basic", name="Basic", description="Entry plan for individual researchers", currency="USD",
         monthly_price_usd=12, yearly_price_usd=58, monthly_word_limit=15000, per_input_word_limit=1500,
         features=["All AI models", "Proofread support", "Unlimited alternatives"], is_active=True, sort_order=1),
    dict(plan_key="pro", name="Pro", description="Popular plan for serious writing workflows", currency="USD",
         monthly_price_usd=19, yearly_price_usd=91, monthly_word_limit=50000, per_input_word_limit=3000,
         features=["All AI models", "Premium writing engine", "Priority generation"], is_active=True, sort_order=2),
    dict(plan_key="advanced", name="Advanced", description="High-volume plan for teams and labs", currency="USD",
         monthly_price_usd=39, yearly_price_usd=187, monthly_word_limit=200000, per_input_word_limit=5000,
         features=["All AI models", "Premium engine", "Highest limits"], is_active=True, sort_order=3),
]


async def ensure_pricing_seeded(db: AsyncSession) -> None:
    has_any = await db.scalar(select(PricingPlan.id).limit(1))
    if has_any:
        return
    for row in DEFAULT_PRICING:
        db.add(PricingPlan(**row))
    await db.commit()


# ------------------------------------------------------------------ reviews
class ScientificJudgment(BaseModel):
    revision: str = Field(pattern=r"^[a-f0-9]{64}$")
    outcome: Literal["revise", "reviewed"]
    note: str = Field(min_length=1, max_length=1500, pattern=r"^[^\x00]+$")


@router.get("/projects/{project_id}/submission-checklist")
async def checklist(project_id: uuid.UUID, user: User = Depends(current_user), db: AsyncSession = Depends(get_db)):
    project = await load_project(db, project_id, user)
    return await submission_checklist(db, project)


@router.post("/projects/{project_id}/submission-checklist/judgment", status_code=204)
async def record_judgment(project_id: uuid.UUID, body: ScientificJudgment, request: Request,
                          user: User = Depends(current_user), db: AsyncSession = Depends(get_db)):
    project = await load_project(db, project_id, user, "reviewer")
    if not body.note.strip():
        raise HTTPException(422, "Describe your review of scientific validity")
    current = await submission_checklist(db, project)
    if current["revision"] != body.revision:
        raise HTTPException(409, "The manuscript or evidence changed. Refresh the checklist before recording review.")
    db.add(WritingReview(project_id=project.id, kind="scientific_judgment", created_by=user.id,
                         summary=body.note.strip(), metrics={"revision": body.revision, "outcome": body.outcome}))
    await audit(db, request, user.id, "review.scientific_judgment", "project", str(project.id), outcome=body.outcome)
    await db.commit()


@router.get("/projects/{project_id}/reviews", response_model=list[ReviewOut])
async def list_reviews(project_id: uuid.UUID, kind: str | None = None, section_id: uuid.UUID | None = None,
                       limit: int = 20, user: User = Depends(current_user), db: AsyncSession = Depends(get_db)):
    await load_project(db, project_id, user)
    stmt = select(WritingReview).where(WritingReview.project_id == project_id)
    if kind:
        stmt = stmt.where(WritingReview.kind == kind)
    if section_id:
        stmt = stmt.where(WritingReview.section_id == section_id)
    if kind == "coverage":
        # The history picker needs only metadata; fetch checkpoints and findings for the selected report.
        columns = (WritingReview.id, WritingReview.section_id, WritingReview.kind, WritingReview.summary,
                   WritingReview.created_at)
        rows = await db.execute(stmt.with_only_columns(*columns).order_by(WritingReview.created_at.desc())
                                .limit(min(limit, 100)))
        return [ReviewOut(**row, metrics={}, issues=[], scores={}) for row in rows.mappings()]
    return (await db.scalars(stmt.order_by(WritingReview.created_at.desc()).limit(min(limit, 100)))).all()


@router.get("/reviews/{review_id}", response_model=ReviewOut)
async def get_review(review_id: uuid.UUID, user: User = Depends(current_user), db: AsyncSession = Depends(get_db)):
    r = await db.get(WritingReview, review_id)
    if r is None:
        raise HTTPException(404, "Review not found")
    project = await load_project(db, r.project_id, user)
    if r.kind == "coverage":
        manifest, _ = await snapshot(db, project)
        saved_ids = {s["id"] for s in r.metrics["manifest"]}
        metrics = {**r.metrics, "stale": stale_sections(r.metrics, manifest),
                   "added": [s["title"] for s in manifest if s["id"] not in saved_ids],
                   "questions_changed": r.metrics["questions_hash"] != questions_hash(project)}
        return ReviewOut.model_validate(r).model_copy(update={"metrics": metrics})
    return r


# ------------------------------------------------------------------ pricing
@router.get("/pricing", response_model=list[PricingPlanOut])
async def list_pricing(db: AsyncSession = Depends(get_db)):
    await ensure_pricing_seeded(db)
    return (await db.scalars(select(PricingPlan).where(PricingPlan.is_active.is_(True))
                             .order_by(PricingPlan.sort_order.asc(), PricingPlan.monthly_price_usd.asc()))).all()


@router.get("/admin/pricing", response_model=list[PricingPlanOut], dependencies=[Depends(require_admin)])
async def admin_list_pricing(db: AsyncSession = Depends(get_db)):
    await ensure_pricing_seeded(db)
    return (await db.scalars(select(PricingPlan).order_by(PricingPlan.sort_order.asc(), PricingPlan.created_at.asc()))
            ).all()


@router.post("/admin/pricing", response_model=PricingPlanOut, dependencies=[Depends(require_admin)])
async def admin_upsert_pricing(body: PricingPlanUpsert, db: AsyncSession = Depends(get_db)):
    plan = await db.scalar(select(PricingPlan).where(PricingPlan.plan_key == body.plan_key))
    data = body.model_dump()
    if plan is None:
        plan = PricingPlan(**data)
        db.add(plan)
    else:
        for k, v in data.items():
            setattr(plan, k, v)
    await db.commit()
    await db.refresh(plan)
    return plan


@router.get("/billing/summary")
async def billing_summary(user: User = Depends(current_user), db: AsyncSession = Depends(get_db)):
    await ensure_pricing_seeded(db)
    sub = await db.scalar(select(Subscription).where(Subscription.user_id == user.id))
    recent = (await db.scalars(select(BillingPayment).where(BillingPayment.user_id == user.id)
                               .order_by(BillingPayment.created_at.desc()).limit(10))).all()
    return {
        "subscription": {
            "plan": sub.plan if sub else "free",
            "status": sub.status if sub else "active",
            "trial_ends_at": sub.trial_ends_at if sub else None,
            "trial_used": sub.trial_used if sub else False,
            "monthly_token_quota": sub.monthly_token_quota if sub else settings.default_monthly_token_quota,
        },
        "payment_gateway": {"provider": "razorpay", "enabled": razorpay_configured()},
        "recent_payments": [{
            "id": str(p.id), "plan_key": p.plan_key, "billing_cycle": p.billing_cycle, "amount_usd": p.amount_usd,
            "charge_currency": p.charge_currency, "amount_charged": p.amount_charged,
            "fx_rate_usd_to_inr": p.fx_rate_usd_to_inr, "status": p.status, "created_at": p.created_at,
        } for p in recent],
    }


@router.post("/billing/razorpay/order", response_model=RazorpayOrderOut)
async def billing_create_razorpay_order(body: RazorpayOrderIn, user: User = Depends(current_user),
                                        db: AsyncSession = Depends(get_db)):
    if not razorpay_configured():
        raise HTTPException(503, "Razorpay is not configured")
    await ensure_pricing_seeded(db)
    plan = await db.scalar(select(PricingPlan).where(PricingPlan.plan_key == body.plan_key,
                                                     PricingPlan.is_active.is_(True)))
    if plan is None:
        raise HTTPException(404, "Plan not found")
    price = plan.yearly_price_usd if body.billing_cycle == "yearly" else plan.monthly_price_usd
    amount_usd = float(price or 0)
    if amount_usd <= 0:
        raise HTTPException(400, "Selected plan does not require payment")

    # Indian live Razorpay accounts settle in INR only (no cross-border settlement)
    # unless explicitly enabled, so the USD plan price is converted to INR using a
    # live exchange rate fetched fresh for every order (never a cached/stale rate).
    charge_currency = settings.razorpay_settlement_currency or plan.currency
    if charge_currency != plan.currency:
        fx_rate = await get_usd_to_inr_rate()
        amount_charged = round(amount_usd * fx_rate, 2)
    else:
        fx_rate = 1.0
        amount_charged = amount_usd
    amount_minor = int(Decimal(str(amount_charged * 100)).quantize(Decimal("1")))

    receipt = new_receipt()
    order = await create_order(
        amount_minor=amount_minor,
        currency=charge_currency,
        receipt=receipt,
        notes={"user_id": str(user.id), "plan_key": plan.plan_key, "billing_cycle": body.billing_cycle,
               "amount_usd": str(amount_usd), "fx_rate_usd_to_inr": str(fx_rate)},
    )
    sub = await db.scalar(select(Subscription).where(Subscription.user_id == user.id))
    payment = BillingPayment(
        user_id=user.id,
        subscription_id=sub.id if sub else None,
        provider="razorpay",
        plan_key=plan.plan_key,
        billing_cycle=body.billing_cycle,
        currency=plan.currency,
        amount_usd=amount_usd,
        amount_minor=amount_minor,
        charge_currency=charge_currency,
        amount_charged=amount_charged,
        fx_rate_usd_to_inr=fx_rate,
        status="created",
        provider_order_id=order["id"],
        provider_payload=order,
    )
    db.add(payment)
    await db.commit()
    return RazorpayOrderOut(
        order_id=order["id"], amount_minor=amount_minor, currency=charge_currency,
        key_id=settings.razorpay_key_id or "", plan_key=plan.plan_key, billing_cycle=body.billing_cycle,
        amount_usd=amount_usd, fx_rate_usd_to_inr=fx_rate,
    )


@router.post("/billing/razorpay/verify")
async def billing_verify_razorpay_payment(body: RazorpayVerifyIn, request: Request,
                                          user: User = Depends(current_user), db: AsyncSession = Depends(get_db)):
    payment = await db.scalar(select(BillingPayment).where(BillingPayment.provider_order_id == body.razorpay_order_id,
                                                           BillingPayment.user_id == user.id))
    if payment is None:
        raise HTTPException(404, "Payment order not found")
    if not verify_signature(order_id=body.razorpay_order_id, payment_id=body.razorpay_payment_id,
                            signature=body.razorpay_signature):
        payment.status = "failed"
        await db.commit()
        raise HTTPException(400, "Invalid Razorpay signature")
    sub = await db.scalar(select(Subscription).where(Subscription.user_id == user.id))
    if sub is None:
        sub = Subscription(user_id=user.id, plan="free", status="active")
        db.add(sub)
        await db.flush()
    plan = await db.scalar(select(PricingPlan).where(PricingPlan.plan_key == payment.plan_key))
    if plan is None:
        raise HTTPException(404, "Plan not found")
    sub.plan = plan.plan_key
    sub.status = "active"
    sub.trial_ends_at = None
    sub.monthly_token_quota = (
        plan.monthly_word_limit * 10
        if (plan.plan_key != "free" and plan.monthly_word_limit > 0)
        else settings.default_monthly_token_quota
    )
    sub.period_start = datetime.now(UTC)
    payment.subscription_id = sub.id
    payment.provider_payment_id = body.razorpay_payment_id
    payment.provider_signature = body.razorpay_signature
    payment.status = "paid"
    await audit(db, request, user.id, "billing.payment_verified", "payment", str(payment.id), plan=plan.plan_key,
                cycle=payment.billing_cycle)
    await db.commit()
    return {"ok": True, "plan": sub.plan, "status": sub.status}

# ------------------------------------------------------------------ exports
@router.get("/templates")
async def templates():
    return [{"key": t.key, "name": t.name, "citation_style": t.citation_style, "columns": t.columns,
             "abstract_max_words": t.abstract_max_words, "keywords": [t.keywords_min, t.keywords_max],
             "required_sections": list(t.required_sections), "ai_disclosure": t.ai_disclosure, "notes": t.notes}
            for t in TEMPLATES.values()]


@router.get("/projects/{project_id}/handoff")
async def handoff_history(project_id: uuid.UUID, user: User = Depends(current_user),
                          db: AsyncSession = Depends(get_db)):
    await load_project(db, project_id, user)
    packages = await db.scalars(select(DocumentExport).where(
        DocumentExport.project_id == project_id, DocumentExport.format == "package"
    ).order_by(DocumentExport.created_at.desc()))
    history = [ExportOut.model_validate(item) for item in packages]
    return {"packages": history, "revision": (await load_snapshot(db, project_id)).revision if history else None}


@router.post("/projects/{project_id}/handoff/preview")
async def preview_package(project_id: uuid.UUID, body: PackageOptions, user: User = Depends(current_user),
                          db: AsyncSession = Depends(get_db)):
    await load_project(db, project_id, user, "editor")
    snapshot = await load_snapshot(db, project_id)
    return prepare_package(snapshot, body).preview()


@router.post("/projects/{project_id}/handoff", response_model=ExportOut, status_code=201)
async def freeze_package(project_id: uuid.UUID, body: FreezeRequest, request: Request,
                         user: User = Depends(current_user), db: AsyncSession = Depends(get_db)):
    project = await load_project(db, project_id, user, "editor")
    snapshot = await load_snapshot(db, project_id)
    package = prepare_package(snapshot, body.options)
    if package.token != body.preview_token:
        raise HTTPException(409, "Project or package selections changed. Preview the package again.")
    frozen_at = datetime.now(UTC)
    try:
        data = await asyncio.to_thread(package.archive, body.options.format, frozen_at)
    except ValueError as exc:
        raise HTTPException(422, f"Cannot prepare package: {exc}") from exc
    package_id = uuid.uuid4()
    key = f"exports/{project_id}/{package_id}.zip"
    prefix = "anonymous" if body.options.anonymous else "submission"
    item = DocumentExport(
        id=package_id, project_id=project_id, requested_by=user.id, template=project.template,
        format="package", status="ready", storage_key=key, package_revision=snapshot.revision,
        filename=f"{prefix}-{body.options.format}-{frozen_at:%Y%m%d-%H%M%S}.zip", created_at=frozen_at,
        warnings=package.warnings,
    )
    db.add(item)
    await audit(db, request, user.id, "handoff.freeze", "export", str(package_id), project_id=str(project_id))
    await db.flush()
    await storage.put_bytes(key, data, "application/zip")
    try:
        await db.commit()
    except SQLAlchemyError:
        await storage.delete(key)
        raise
    await db.refresh(item)
    return item


@router.post("/projects/{project_id}/exports", response_model=ExportOut, status_code=202)
async def create_export(project_id: uuid.UUID, body: ExportCreate, request: Request,
                        user: User = Depends(current_user), db: AsyncSession = Depends(get_db)):
    p = await load_project(db, project_id, user)
    if body.idempotency_key:
        existing = await db.scalar(select(DocumentExport).where(DocumentExport.project_id == p.id,
                                                                DocumentExport.idempotency_key == body.idempotency_key))
        if existing:
            return existing
    tpl = get_template(body.template or p.template)
    if (tpl.key == "thesis") != (p.paper_type == "thesis"):
        raise HTTPException(422, "Choose a layout matching the project type")
    exp = DocumentExport(project_id=p.id, requested_by=user.id, format=body.format, template=tpl.key,
                         idempotency_key=body.idempotency_key, warnings=[])
    db.add(exp)
    await audit(db, request, user.id, "export.create", "project", str(p.id), format=body.format)
    await db.commit()
    await db.refresh(exp)
    await get_dispatcher().export(exp.id)
    await db.refresh(exp)
    return exp


@router.get("/projects/{project_id}/exports", response_model=list[ExportOut])
async def list_exports(project_id: uuid.UUID, user: User = Depends(current_user), db: AsyncSession = Depends(get_db)):
    await load_project(db, project_id, user)
    return (await db.scalars(select(DocumentExport).where(DocumentExport.project_id == project_id,
                                                         DocumentExport.format != "package")
                             .order_by(DocumentExport.created_at.desc()).limit(50))).all()


@router.get("/exports/{export_id}", response_model=ExportOut)
async def get_export(export_id: uuid.UUID, user: User = Depends(current_user), db: AsyncSession = Depends(get_db)):
    exp = await db.get(DocumentExport, export_id)
    if exp is None:
        raise HTTPException(404, "Export not found")
    await load_project(db, exp.project_id, user)
    return exp


@router.get("/exports/{export_id}/download")
async def download_export(export_id: uuid.UUID, user: User = Depends(current_user), db: AsyncSession = Depends(get_db)):
    exp = await db.get(DocumentExport, export_id)
    if exp is None:
        raise HTTPException(404, "Export not found")
    await load_project(db, exp.project_id, user)
    if exp.status != "ready" or not exp.storage_key:
        raise HTTPException(409, f"Export is {exp.status}")
    data = await storage.get_bytes(exp.storage_key)
    mime = "application/zip" if exp.format == "package" else EXPORTERS[exp.format][2]
    return Response(data, media_type=mime, headers={
        "Content-Disposition": f'attachment; filename="{exp.filename}"', "Cache-Control": "private, no-store"})


@router.get("/projects/{project_id}/preview")
async def preview(project_id: uuid.UUID, format: str = "markdown", user: User = Depends(current_user),
                  db: AsyncSession = Depends(get_db)):
    """Synchronous preview (markdown / latex source) with formatting warnings."""
    await load_project(db, project_id, user)
    if format not in ("markdown", "latex"):
        raise HTTPException(400, "Preview supports markdown or latex")
    doc = await build_paper_doc(db, project_id)
    if format == "markdown":
        content = EXPORTERS["markdown"][0](doc).decode()
    else:
        from app.services.export.exporters import to_latex

        content = to_latex(doc)[0]
    return {"content": content, "warnings": doc.export_warnings(format)}


# ------------------------------------------------------------------ transparency
@router.get("/projects/{project_id}/transparency")
async def transparency(project_id: uuid.UUID, user: User = Depends(current_user), db: AsyncSession = Depends(get_db)):
    """AI contribution log summary + venue AI-disclosure requirements."""
    p = await load_project(db, project_id, user)
    logs = (await db.scalars(select(AIGenerationLog).where(AIGenerationLog.project_id == p.id))).all()
    sections = (await db.scalars(select(ResearchSection).where(ResearchSection.project_id == p.id)
                                 .order_by(ResearchSection.position))).all()
    refs = (await db.execute(select(Reference.verification_status, func.count()).where(
        Reference.project_id == p.id).group_by(Reference.verification_status))).all()
    claims = (await db.execute(select(EvidenceClaim.status, func.count()).where(
        EvidenceClaim.project_id == p.id).group_by(EvidenceClaim.status))).all()
    per_section = []
    for s in sections:
        sl = [lg for lg in logs if lg.section_id == s.id]
        per_section.append({
            "section_id": str(s.id), "title": s.title, "origin": s.origin, "version": s.version,
            "ai_suggestions": len(sl),
            "accepted": sum(1 for lg in sl if lg.author_decision == "accepted"),
            "modified": sum(1 for lg in sl if lg.author_decision == "modified"),
            "rejected": sum(1 for lg in sl if lg.author_decision == "rejected"),
            "status": s.status,
        })
    by_agent: dict[str, dict] = {}
    for lg in logs:
        a = by_agent.setdefault(lg.agent, {"calls": 0, "tokens": 0, "cost_usd": 0.0, "errors": 0})
        a["calls"] += 1
        a["tokens"] += lg.prompt_tokens + lg.completion_tokens
        a["cost_usd"] = round(a["cost_usd"] + lg.cost_usd, 6)
        a["errors"] += lg.status != "success"
    tpl = get_template(p.template)
    return {
        "sections": per_section, "agents": by_agent,
        "models": sorted({f"{lg.provider}:{lg.model}" for lg in logs if lg.provider != "none"}),
        "references": dict(refs), "evidence_claims": dict(claims),
        "local_share": round(sum(1 for lg in logs if lg.cost_usd == 0) / len(logs), 3) if logs else None,
        "venue_policy": {"template": tpl.name, "requirement": tpl.ai_disclosure},
        "suggested_disclosure": await ai_disclosure_text(db, p.id),
    }


# ------------------------------------------------------------------ usage & dashboard
@router.get("/usage")
async def usage(user: User = Depends(current_user), db: AsyncSession = Depends(get_db)):
    sub = await db.scalar(select(Subscription).where(Subscription.user_id == user.id))
    since = sub.period_start if sub else datetime(1970, 1, 1, tzinfo=UTC)
    rows = (await db.execute(select(AIGenerationLog.provider, AIGenerationLog.model, func.count(),
                                    func.sum(AIGenerationLog.prompt_tokens + AIGenerationLog.completion_tokens),
                                    func.sum(AIGenerationLog.cost_usd), func.avg(AIGenerationLog.latency_ms))
                             .where(AIGenerationLog.user_id == user.id, AIGenerationLog.created_at >= since)
                             .group_by(AIGenerationLog.provider, AIGenerationLog.model))).all()
    return {
        "plan": sub.plan if sub else None, "status": sub.status if sub else None,
        "period_start": since, "monthly_paid_token_quota": sub.monthly_token_quota if sub else 0,
        "paid_tokens_used": sub.paid_tokens_used if sub else 0,
        "local_tokens_used": sub.local_tokens_used if sub else 0,
        "cost_usd_period": round(sub.cost_usd_period, 4) if sub else 0,
        "trial_ends_at": sub.trial_ends_at if sub else None,
        "trial_used": sub.trial_used if sub else False,
        "payment_gateway_enabled": razorpay_configured(),
        "by_model": [{"provider": r[0], "model": r[1], "calls": r[2], "tokens": int(r[3] or 0),
                      "cost_usd": round(float(r[4] or 0), 4), "avg_latency_ms": int(r[5] or 0)} for r in rows],
    }


@router.get("/dashboard")
async def dashboard(user: User = Depends(current_user), db: AsyncSession = Depends(get_db)):
    from app.api.v1.projects import list_projects

    projects = await list_projects(user, db)
    pids = [p.id for p in projects]
    runs = (await db.scalars(select(AgentRun).where(AgentRun.project_id.in_(pids or [uuid.uuid4()]))
                             .order_by(AgentRun.created_at.desc()).limit(8))).all()
    unsupported = await db.scalar(select(func.count()).where(
        EvidenceClaim.project_id.in_(pids or [uuid.uuid4()]),
        EvidenceClaim.status.in_(("unsupported", "contradicted")))) or 0
    unverified = await db.scalar(select(func.count()).where(
        Reference.project_id.in_(pids or [uuid.uuid4()]),
        Reference.verification_status.in_(("unverified", "not_found", "suspicious", "mismatch")))) or 0
    return {
        "projects": projects[:6], "total_projects": len(projects),
        "total_words": sum(p.word_count for p in projects),
        "recent_runs": [{"id": str(r.id), "project_id": str(r.project_id), "workflow": r.workflow,
                         "status": r.status, "created_at": r.created_at} for r in runs],
        "attention": {"unsupported_claims": unsupported, "unverified_references": unverified},
        "usage": await usage(user, db),
    }


# ------------------------------------------------------------------ LLM status & admin
@router.get("/llm/providers")
async def llm_providers(user: User = Depends(current_user)):
    router_ = get_router()
    return {"policy": settings.llm_routing_policy, "paid_fallback": settings.llm_allow_paid_fallback,
            "providers": await router_.status()}


@router.get("/admin/stats", dependencies=[Depends(require_admin)])
async def admin_stats(db: AsyncSession = Depends(get_db)):
    users = await db.scalar(select(func.count()).select_from(User))
    projects = await db.scalar(select(func.count()).select_from(ResearchProject))
    runs = dict((await db.execute(select(AgentRun.status, func.count()).group_by(AgentRun.status))).all())
    llm = (await db.execute(select(AIGenerationLog.provider, AIGenerationLog.status, func.count(),
                                   func.sum(AIGenerationLog.cost_usd), func.avg(AIGenerationLog.latency_ms))
                            .group_by(AIGenerationLog.provider, AIGenerationLog.status))).all()
    return {"users": users, "projects": projects, "runs": runs,
            "llm": [{"provider": r[0], "status": r[1], "calls": r[2], "cost_usd": float(r[3] or 0),
                     "avg_latency_ms": int(r[4] or 0)} for r in llm]}


class GrantSubscriptionIn(BaseModel):
    email: str = Field(min_length=3, max_length=320)
    plan_key: str = Field(min_length=1, max_length=40)
    status: str = Field(default="active", pattern="^(active|trialing|expired|canceled)$")
    trial_days: int | None = Field(default=None, ge=1, le=365)


@router.post("/admin/subscriptions/grant")
async def admin_grant_subscription(
    body: GrantSubscriptionIn,
    request: Request,
    admin: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    target = await db.scalar(select(User).where(User.email == body.email.strip().lower()))
    if target is None:
        raise HTTPException(404, "User not found")
    await ensure_pricing_seeded(db)
    plan = await db.scalar(select(PricingPlan).where(PricingPlan.plan_key == body.plan_key))
    if plan is None:
        raise HTTPException(404, "Pricing plan not found")
    sub = await db.scalar(select(Subscription).where(Subscription.user_id == target.id))
    if sub is None:
        sub = Subscription(user_id=target.id, plan=plan.plan_key, status=body.status)
        db.add(sub)
    sub.plan = plan.plan_key
    sub.status = body.status
    sub.trial_ends_at = (
        datetime.now(UTC) + timedelta(days=body.trial_days)
        if (body.status == "trialing" and body.trial_days)
        else None
    )
    if sub.status == "trialing":
        sub.monthly_token_quota = max(settings.free_trial_monthly_quota, plan.monthly_word_limit * 10)
    elif plan.plan_key != "free" and plan.monthly_word_limit > 0:
        sub.monthly_token_quota = plan.monthly_word_limit * 10
    else:
        sub.monthly_token_quota = settings.default_monthly_token_quota
    await audit(db, request, admin.id, "admin.subscription_grant", "user", str(target.id),
                email=target.email, plan=plan.plan_key, status=body.status)
    await db.commit()
    return {"ok": True, "email": target.email, "plan": sub.plan, "status": sub.status}


@router.get("/admin/users", dependencies=[Depends(require_admin)])
async def admin_list_users(db: AsyncSession = Depends(get_db)):
    users = (await db.scalars(select(User).order_by(User.created_at.desc()))).all()
    subs = {
        s.user_id: s
        for s in (await db.scalars(select(Subscription))).all()
    }
    return [
        {
            "id": str(u.id),
            "email": u.email,
            "full_name": u.full_name,
            "role": u.role,
            "is_active": u.is_active,
            "created_at": u.created_at,
            "plan": subs[u.id].plan if u.id in subs else "free",
            "subscription_status": subs[u.id].status if u.id in subs else "none",
            "trial_ends_at": subs[u.id].trial_ends_at if u.id in subs else None,
            "paid_tokens_used": subs[u.id].paid_tokens_used if u.id in subs else 0,
            "monthly_token_quota": subs[u.id].monthly_token_quota if u.id in subs else 0,
        }
        for u in users
    ]


class AdminUserUpdateIn(BaseModel):
    is_active: bool | None = None
    role: str | None = Field(default=None, pattern="^(user|admin)$")


@router.patch("/admin/users/{user_id}")
async def admin_update_user(
    user_id: uuid.UUID,
    body: AdminUserUpdateIn,
    request: Request,
    admin: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    target = await db.get(User, user_id)
    if target is None:
        raise HTTPException(404, "User not found")
    if target.id == admin.id and (body.is_active is False or body.role == "user"):
        raise HTTPException(400, "You cannot deactivate or demote your own admin account")
    if body.is_active is not None:
        target.is_active = body.is_active
    if body.role is not None:
        target.role = body.role
    await audit(db, request, admin.id, "admin.user_update", "user", str(target.id),
                is_active=target.is_active, role=target.role)
    await db.commit()
    return {"ok": True, "id": str(target.id), "is_active": target.is_active, "role": target.role}
