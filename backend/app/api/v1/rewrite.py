"""Rewrite an existing paper: upload -> parse sections -> background rewrite -> review -> download."""

from __future__ import annotations

import uuid
from typing import Literal

from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import Response
from pydantic import BaseModel, Field
from starlette.concurrency import run_in_threadpool

from app.core.config import settings
from app.core.deps import ai_rate_limit, current_user
from app.models import User
from app.services import paper_rewrite as pr
from app.services.ai import AIContext, _paid_allowed
from app.services.dispatch import get_dispatcher
from app.services.documents import InvalidDocument, extract_pages, validate_upload
from app.services.rewrite_pdf import extract_layout

router = APIRouter(prefix="/rewrite", tags=["rewrite"])


async def _own_job(job_id: str, user: User) -> dict:
    job = await pr.load_job(job_id)
    if job is None or (job["user_id"] != str(user.id) and user.role != "admin"):
        raise HTTPException(404, "Rewrite job not found")
    return job


@router.post("/jobs", status_code=201)
async def create_job(file: UploadFile = File(...), mode: Literal["full", "light"] = Form("full"),
                     user: User = Depends(ai_rate_limit)):
    limit = min(settings.max_upload_mb, 40) * 1024 * 1024
    data = await file.read(limit + 1)
    if len(data) > limit:
        raise HTTPException(413, f"File exceeds {settings.max_upload_mb} MB")
    try:
        ctype = validate_upload(file.filename or "upload", file.content_type or "", data, settings.max_upload_mb)
        pages = extract_pages(data, ctype)
    except InvalidDocument as e:
        raise HTTPException(415, str(e)) from None
    if not any(p.text.strip() for p in pages):
        raise HTTPException(400, "No extractable text found (scanned PDFs are not supported yet)")
    try:
        layout = await run_in_threadpool(extract_layout, data) if ctype == "application/pdf" else []
    except InvalidDocument as e:
        raise HTTPException(415, str(e)) from None
    paper = pr.parse_layout(layout) if layout else pr.parse_paper(pages)
    words = (sum(len(p.text.split()) for p in pages) if layout
             else sum(len(" ".join(s.paragraphs).split()) for s in paper.sections))
    if words > pr.MAX_WORDS:
        raise HTTPException(413, f"Paper is {words} words; the limit is {pr.MAX_WORDS} words per rewrite")
    job = pr.new_job(user.id, file.filename or "paper", paper, mode)
    await pr.save_job(job)
    await get_dispatcher().rewrite(job["id"])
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
    if sec.get("kept_original") and (len(sec["original"].split()) > 1500 or len(sec["original"]) > 9000):
        raise HTTPException(422, "This section is too long to retry as one passage. Split it into shorter sections.")
    ctx = AIContext(user_id=uuid.UUID(job["user_id"]), project_id=None, agent="academic_quality_reviewer",
                    task="rewrite_validation", allow_paid=True)
    async with sm() as db:
        paid_ok = await _paid_allowed(db, ctx)
        if sec.get("kept_original") or (paid_ok and pr.collect_review_feedback(sec)):
            # A previous review already left concrete feedback on this exact text: address it before re-scoring,
            # so "Re-check" actually improves the section instead of just re-grading the same words.
            from app.services.ai import complete

            async def complete_fn(req):
                resp, _entry = await complete(db, ctx, req)
                await db.commit()
                return resp

            improved = await pr.improve_section(complete_fn, sec, job["mode"], job["title"])
            if not improved and sec.get("kept_original"):
                raise HTTPException(422, "Retry did not produce a faithful new draft. Original text retained.")
            if improved:
                text, model = improved
                sec["rewritten"] = text
                sec.pop("kept_original", None)
                sec["auto_revised"] = True
                if model not in job["models"]:
                    job["models"].append(model)
    await pr.validate_section(sm, job, sec, paid_ok)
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
    data, filename, ctype = await run_in_threadpool(pr.export_job, job, format, version)
    return Response(data, media_type=ctype, headers={"Content-Disposition": f'attachment; filename="{filename}"'})
