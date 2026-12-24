"""Rewrite an existing paper: upload -> parse sections -> background rewrite -> review -> download."""

from __future__ import annotations

import time
import uuid
from typing import Literal

from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import Response
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from starlette.concurrency import run_in_threadpool

from app.core.config import settings
from app.core.db import get_db
from app.core.deps import ai_rate_limit, current_user
from app.models import PricingPlan, Subscription, User
from app.services import paper_rewrite as pr
from app.services.ai import AIContext, _paid_allowed
from app.services.dispatch import get_dispatcher
from app.services.documents import DOCX_TYPE, InvalidDocument, extract_pages, validate_upload
from app.services.editorial import PROMPT_VERSION, Language, Profile, brief
from app.services.rewrite_docx import word_layout
from app.services.rewrite_pdf import extract_layout
from app.services.rewrite_styles import WritingStyle

router = APIRouter(prefix="/rewrite", tags=["rewrite"])


async def _own_job(job_id: str, user: User) -> dict:
    job = await pr.load_job(job_id)
    if job is None or (job["user_id"] != str(user.id) and user.role != "admin"):
        raise HTTPException(404, "Rewrite job not found")
    return job


@router.post("/jobs", status_code=201)
async def create_job(file: UploadFile | None = File(None), text: str | None = Form(None),
                     mode: Literal["full", "light", "standard"] = Form("full"),
                     profile: Profile = Form("auto"), language: Language = Form("auto"),
                     style: WritingStyle = Form("normal"),
                     user: User = Depends(ai_rate_limit),
                     db: AsyncSession = Depends(get_db)):
    limit = min(settings.max_upload_mb, 40) * 1024 * 1024
    if bool(file) == bool(text and text.strip()):
        raise HTTPException(422, "Provide either one document or non-empty pasted text")
    filename = (file.filename or "upload") if file else "pasted.txt"
    data = await file.read(limit + 1) if file else (text or "").encode()
    if len(data) > limit:
        raise HTTPException(413, f"File exceeds {settings.max_upload_mb} MB")
    try:
        ctype = await run_in_threadpool(validate_upload, filename, file.content_type if file else "text/plain",
                                        data, settings.max_upload_mb)
        pages = await run_in_threadpool(extract_pages, data, ctype)
    except InvalidDocument as e:
        raise HTTPException(415, str(e)) from None
    if not any(p.text.strip() for p in pages):
        raise HTTPException(400, "No extractable text found (scanned PDFs are not supported yet)")
    words = sum(len(p.text.split()) for p in pages)
    effective_max_words = pr.MAX_WORDS
    priority = "high"
    sub = await db.scalar(select(Subscription).where(Subscription.user_id == user.id))
    if sub is not None and sub.status == "active" and sub.plan != "free":
        plan = await db.scalar(select(PricingPlan).where(PricingPlan.plan_key == sub.plan))
        if plan is not None and plan.per_input_word_limit > 0:
            effective_max_words = min(pr.MAX_WORDS, plan.per_input_word_limit)
        priority = "high" if sub.plan in ("pro", "advanced") else "normal"
    if words > effective_max_words:
        raise HTTPException(413, f"Paper is {words} words; the limit is {effective_max_words} words per rewrite")
    try:
        if ctype == DOCX_TYPE:
            layout = await run_in_threadpool(word_layout, data)
        else:
            layout = await run_in_threadpool(extract_layout, data) if ctype == "application/pdf" else []
    except InvalidDocument as e:
        raise HTTPException(415, str(e)) from None
    paper = (await run_in_threadpool(pr.parse_layout, layout) if layout
             else await run_in_threadpool(pr.parse_paper, pages))
    job = pr.new_job(user.id, filename, paper, mode, style)
    if any(len(c["original"]) > 9000 or len(c["original"].split()) > 1500
           for s in job["sections"] for c in s["chunks"]):
        raise HTTPException(422, "An unbroken sentence or expression is too long to edit safely. Split it first.")
    job.update(profile=profile, language=language, stage="queued", prompt_version=PROMPT_VERSION)
    await pr.save_job(job)
    await get_dispatcher().rewrite(job["id"], priority=priority)
    return pr.public_job(job)


@router.get("/jobs/{job_id}")
async def get_job(job_id: str, user: User = Depends(current_user)):
    return pr.public_job(await _own_job(job_id, user))


class SectionEditIn(BaseModel):
    rewritten: str = Field(max_length=100_000)


@router.patch("/jobs/{job_id}/sections/{index}")
async def edit_section(job_id: str, index: int, body: SectionEditIn, user: User = Depends(current_user)):
    job = await _own_job(job_id, user)
    if job["status"] not in ("done", "error"):
        raise HTTPException(409, "Wait until the rewrite and review have finished")
    if not 0 <= index < len(job["sections"]):
        raise HTTPException(404, "Section not found")
    job["sections"][index]["rewritten"] = body.rewritten
    job["sections"][index]["edited"] = True
    job["sections"][index].pop("kept_original", None)
    job["sections"][index].pop("assessment", None)
    job["sections"][index].pop("preservation_issues", None)
    if job["sections"][index].get("quality"):
        job["sections"][index]["quality"] = {"status": "stale"}
        from app.services.quality.rewrite_validation import summarize

        job["quality"] = summarize(job["sections"])
    await pr.save_job(job)
    return pr.public_job(job)


@router.post("/jobs/{job_id}/sections/{index}/validate")
async def validate_section(job_id: str, index: int, request: Request, user: User = Depends(ai_rate_limit)):
    job = await _own_job(job_id, user)
    if not 0 <= index < len(job["sections"]) or job["sections"][index]["verbatim"]:
        raise HTTPException(404, "Section not found")
    if job["status"] not in ("done", "error"):
        raise HTTPException(409, "Wait until the rewrite has finished")
    sm = request.app.state.sessionmaker
    sec = job["sections"][index]
    previous = sec.get("quality") or {}
    if previous.get("reason") == "rate_limit" and previous["retry_at"] > time.time():
        raise HTTPException(429, "Review paused until the reviewer quota resets.",
                            headers={"Retry-After": str(int(previous["retry_at"] - time.time()) + 1)})
    improved = None
    if sec.get("kept_original") and (len(sec["original"].split()) > 1500 or len(sec["original"]) > 9000):
        raise HTTPException(422, "This section is too long to retry as one passage. Split it into shorter sections.")
    ctx = AIContext(user_id=uuid.UUID(job["user_id"]), project_id=None, agent="academic_quality_reviewer",
                    task="rewrite_validation", allow_paid=True)
    async with sm() as db:
        paid_ok = await _paid_allowed(db, ctx)
        if paid_ok and not sec.get("edited") and (sec.get("kept_original") or pr.collect_review_feedback(sec)):
            # A previous review already left concrete feedback on this exact text: address it before re-scoring,
            # so "Re-check" actually improves the section instead of just re-grading the same words.
            from app.services.ai import complete

            async def complete_fn(req):
                resp, _entry = await complete(db, ctx, req)
                await db.commit()
                return resp

            improved = await pr.improve_section(complete_fn, sec, job["mode"], job["title"],
                                                 pr.document_context(job, sec, draft=True),
                                                 style=job.get("style", "normal"), brief=brief(job, sec["original"]))
            if not improved and sec.get("kept_original"):
                raise HTTPException(422, "Retry did not produce a faithful new draft. Original text retained.")
            if improved:
                text, model = improved
                sec["rewritten"] = text
                sec["writer"] = model
                sec.pop("kept_original", None)
                sec.pop("preservation_issues", None)
                sec["auto_revised"] = True
                if model not in job["models"]:
                    job["models"].append(model)
    await pr.validate_section(sm, job, sec, paid_ok)
    if improved and not sec["quality"].get("passed"):
        raise HTTPException(422, "The proposed revision did not pass independent review. Previous text retained.")
    await pr.save_job(job)
    return pr.public_job(job)


@router.get("/jobs/{job_id}/download")
async def download(job_id: str, format: Literal["docx", "pdf", "txt"] = "docx",
                   version: Literal["rewritten", "original"] = "rewritten", user: User = Depends(current_user)):
    job = await _own_job(job_id, user)
    try:
        await pr.load_layout(job)
    except ValueError as e:
        raise HTTPException(410, str(e)) from None
    try:
        data, filename, ctype = await run_in_threadpool(pr.export_job, job, format, version)
    except (OSError, ValueError) as exc:
        pr.log.warning("rewrite_export_failed", job_id=job_id, format=format, error=type(exc).__name__)
        raise HTTPException(503, "Export failed. Your document is unchanged. Retry or select another format.") from None
    return Response(data, media_type=ctype, headers={"Content-Disposition": f'attachment; filename="{filename}"'})
