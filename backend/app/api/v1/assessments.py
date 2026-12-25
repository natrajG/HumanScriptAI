"""Authorized, immutable assessment inputs and independently queued engines."""

import asyncio
import hashlib
import json
import uuid
from datetime import UTC, datetime, timedelta
from typing import Literal

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, Request, UploadFile
from fastapi.responses import Response
from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.db import get_db
from app.core.deps import ai_rate_limit, audit, current_user, load_project, load_section, require_admin
from app.core.logging import get_logger
from app.models import (
    AssessmentFeedback,
    AssessmentJob,
    AssessmentSnapshot,
    EvidenceClaim,
    ProjectAuthor,
    QualityRubric,
    Reference,
    ResearchProject,
    ResearchSection,
    SectionVersion,
    SourceDocument,
    User,
)
from app.schemas.assessment import AssessmentIn, FeedbackIn, RubricIn, SnapshotIn
from app.services import storage
from app.services.assessment import similarity
from app.services.assessment.indicators import MODEL_CARD
from app.services.assessment.indicators import VERSION as INDICATOR_VERSION
from app.services.assessment.quality import DEFAULT_RUBRIC
from app.services.assessment.quality import VERSION as QUALITY_VERSION
from app.services.assessment.reports import report_bytes
from app.services.assessment.segments import segment_pages
from app.services.dispatch import get_dispatcher
from app.services.documents import InvalidDocument, PageText, extract_pages, validate_upload
from app.services.paper_rewrite import load_job
from app.services.quality.metrics import words
from app.services.section_tree import outline_entries

router = APIRouter(prefix="/assessments", tags=["assessments"])
log = get_logger(__name__)


async def _snapshot(db, sid, user, role="viewer"):
    snap = await db.get(AssessmentSnapshot, sid)
    if snap is None:
        raise HTTPException(404, "Assessment input not found")
    if snap.project_id:
        await load_project(db, snap.project_id, user, role)
    elif snap.user_id != user.id:
        raise HTTPException(404, "Assessment input not found")
    return snap


async def _job(db, jid, user, role="viewer", lock=False):
    stmt = select(AssessmentJob).where(AssessmentJob.id == jid)
    job = await db.scalar(stmt.with_for_update() if lock else stmt)
    if job is None:
        raise HTTPException(404, "Assessment not found")
    snap = await _snapshot(db, job.snapshot_id, user, role)
    return job, snap


def _job_out(job):
    return {
        k: getattr(job, k)
        for k in (
            "id",
            "snapshot_id",
            "engine",
            "engine_version",
            "configuration",
            "status",
            "attempts",
            "progress",
            "result",
            "error",
            "created_at",
            "finished_at",
        )
    }


async def _context(db, project_id):
    refs = (await db.scalars(select(Reference).where(Reference.project_id == project_id))).all()
    claims = (await db.scalars(select(EvidenceClaim).where(EvidenceClaim.project_id == project_id))).all()
    return {
        "references": [
            {
                **{
                    k: getattr(r, k)
                    for k in (
                        "cite_key",
                        "title",
                        "authors",
                        "year",
                        "venue",
                        "doi",
                        "verification_status",
                        "verification_details",
                    )
                },
                "verified_at": r.verified_at.isoformat() if r.verified_at else None,
            }
            for r in refs
        ],
        "claims": [
            {k: getattr(c, k) for k in ("claim_text", "source_passage", "locator", "status", "notes")} for c in claims
        ],
    }


async def _capture(db, request, user, title, pages, source, project_id=None, context=None):
    roles = {s["page"]: s["role"] for s in source.get("sections", [])}
    text, segments, warnings = segment_pages(pages, manuscript_roles=roles)
    if not text.strip():
        raise HTTPException(422, "No extractable text. Scanned PDFs require OCR outside this tool.")
    if "\x00" in text:
        raise HTTPException(422, "Document contains unsupported NUL characters; correct extraction before assessment.")
    if len(text) > 200_000 or len(words(text)) > settings.assessment_max_words or len(segments) > 5000:
        raise HTTPException(413, f"Assessment limit: {settings.assessment_max_words} words / "
                                 "200,000 characters / 5,000 segments")
    context = {**(context or {}), "headings": [text[s["start"] : s["end"]] for s in segments if s["kind"] == "heading"]}
    digest = hashlib.sha256(text.encode()).hexdigest()
    existing = await db.scalar(
        select(AssessmentSnapshot)
        .where(
            AssessmentSnapshot.user_id == user.id,
            AssessmentSnapshot.project_id == project_id,
            AssessmentSnapshot.content_hash == digest,
            AssessmentSnapshot.source == source,
            AssessmentSnapshot.context == context,
        )
        .limit(1)
    )
    if existing:
        return existing
    snap = AssessmentSnapshot(
        user_id=user.id,
        project_id=project_id,
        title=title,
        text=text,
        content_hash=digest,
        segments=segments,
        source=source,
        context=context,
        warnings=warnings,
    )
    db.add(snap)
    await db.flush()
    await audit(
        db,
        request,
        user.id,
        "assessment.capture",
        "assessment_snapshot",
        str(snap.id),
        content_hash=digest,
        source_kind=source["kind"],
    )
    await db.commit()
    return snap


@router.get("/metadata")
async def metadata(user: User = Depends(current_user), db: AsyncSession = Depends(get_db)):
    rubrics = (await db.scalars(select(QualityRubric).order_by(QualityRubric.created_at.desc()))).all()
    return {
        "indicator": MODEL_CARD,
        "rubrics": [r.definition for r in rubrics] + [DEFAULT_RUBRIC],
        "max_words": settings.assessment_max_words,
        "daily_jobs": settings.assessment_daily_jobs,
        "privacy": "Local assessment; no training or external text-processing calls. Project members can access "
        "project reports. Standalone reports are private to their owner. Delete inputs to delete reports.",
    }


@router.post("/rubrics", status_code=201)
async def create_rubric(
    body: RubricIn, request: Request, user: User = Depends(require_admin), db: AsyncSession = Depends(get_db)
):
    if body.version == QUALITY_VERSION or await db.scalar(
        select(QualityRubric.id).where(QualityRubric.version == body.version)
    ):
        raise HTTPException(409, "Rubric versions are immutable; choose a new version")
    row = QualityRubric(version=body.version, definition={**DEFAULT_RUBRIC, **body.model_dump()}, created_by=user.id)
    db.add(row)
    await audit(db, request, user.id, "assessment.rubric_create", "quality_rubric", body.version)
    await db.commit()
    return row.definition


@router.post("/snapshots", status_code=201)
async def capture(
    body: SnapshotIn, request: Request, user: User = Depends(ai_rate_limit), db: AsyncSession = Depends(get_db)
):
    project_id, context = body.project_id, {}
    if project_id:
        await load_project(db, project_id, user, "reviewer")
    source = {"kind": "paste"}
    title = body.title
    if body.section_id:
        sec, project = await load_section(db, body.section_id, user, "reviewer")
        if project_id and project_id != project.id:
            raise HTTPException(400, "Section does not belong to selected project")
        project_id = project.id
        saved = sec
        if body.version_id:
            saved = await db.get(SectionVersion, body.version_id)
            if saved is None or saved.section_id != sec.id:
                raise HTTPException(404, "Saved version not found")
        pages = [PageText(1, saved.content_text)]
        title = sec.title
        source = {
            "kind": "section",
            "section_id": str(sec.id),
            "version": saved.version,
            "version_id": str(body.version_id) if body.version_id else None,
        }
        context = await _context(db, project_id)
    elif body.document_id:
        doc = await db.get(SourceDocument, body.document_id)
        if doc is None:
            raise HTTPException(404, "Document not found")
        await load_project(db, doc.project_id, user, "reviewer")
        if project_id and project_id != doc.project_id:
            raise HTTPException(400, "Document does not belong to selected project")
        project_id, title = doc.project_id, doc.filename
        data = await storage.get_bytes(doc.storage_key)
        pages = await _extract(data, doc.content_type)
        source = {"kind": "document", "document_id": str(doc.id), "file_hash": doc.sha256}
    elif body.rewrite_id:
        job = await load_job(body.rewrite_id)
        if job is None or job["user_id"] != str(user.id):
            raise HTTPException(404, "Rewrite not found")
        if job["status"] not in ("done", "validating"):
            raise HTTPException(409, "Wait for rewriting to finish")
        title = job["title"]
        text = "\n\n".join(f"{s['heading']}\n\n{s['rewritten'] or s['original']}" for s in job["sections"])
        pages = [PageText(1, text)]
        source = {"kind": "rewrite", "rewrite_id": body.rewrite_id}
    elif body.text is not None:
        pages = [PageText(1, body.text)]
    else:
        project = await load_project(db, project_id, user, "reviewer")
        sections = (
            await db.scalars(
                select(ResearchSection)
                .where(ResearchSection.project_id == project_id)
                .order_by(ResearchSection.position)
            )
        ).all()
        title = project.title
        entries = outline_entries(sections, project.paper_type == "thesis")
        pages = [PageText(i + 1, f"## {e.title}\n\n{e.section.content_text}") for i, e in enumerate(entries)]
        source = {
            "kind": "manuscript",
            "sections": [
                {"section_id": str(e.section.id), "version": e.section.version, "page": i + 1, "role": e.role}
                for i, e in enumerate(entries)
            ],
        }
        context = await _context(db, project_id)
    return await _capture(db, request, user, title, pages, source, project_id, context)


async def _extract(data, ctype):
    try:
        return await asyncio.to_thread(extract_pages, data, ctype, strict=True)
    except InvalidDocument as e:
        raise HTTPException(422, str(e)) from None


@router.post("/uploads", status_code=201)
async def upload(
    request: Request,
    file: UploadFile = File(...),
    project_id: uuid.UUID | None = Form(None),
    user: User = Depends(ai_rate_limit),
    db: AsyncSession = Depends(get_db),
):
    if project_id:
        await load_project(db, project_id, user, "reviewer")
    data = await file.read(min(settings.max_upload_mb, 20) * 1024 * 1024 + 1)
    try:
        ctype = validate_upload(file.filename or "", file.content_type or "", data, min(settings.max_upload_mb, 20))
    except InvalidDocument as e:
        raise HTTPException(415, str(e)) from None
    pages = await _extract(data, ctype)
    return await _capture(
        db,
        request,
        user,
        (file.filename or "Upload")[:500],
        pages,
        {
            "kind": "upload",
            "file_hash": hashlib.sha256(data).hexdigest(),
            "filename": (file.filename or "Upload")[:500],
        },
        project_id,
    )


@router.get("/snapshots")
async def history(
    project_id: uuid.UUID | None = None,
    limit: int = Query(30, ge=1, le=100),
    offset: int = Query(0, ge=0),
    user: User = Depends(current_user),
    db: AsyncSession = Depends(get_db),
):
    stmt = select(AssessmentSnapshot)
    if project_id:
        await load_project(db, project_id, user)
        stmt = stmt.where(AssessmentSnapshot.project_id == project_id)
    else:
        accessible = select(ResearchProject.id).where(
            (ResearchProject.owner_id == user.id)
            | ResearchProject.id.in_(select(ProjectAuthor.project_id).where(ProjectAuthor.user_id == user.id))
        )
        stmt = stmt.where(
            AssessmentSnapshot.user_id == user.id,
            (AssessmentSnapshot.project_id.is_(None)) | AssessmentSnapshot.project_id.in_(accessible),
        )
    rows = (await db.scalars(stmt.order_by(AssessmentSnapshot.created_at.desc()).offset(offset).limit(limit))).all()
    return [
        {k: getattr(r, k) for k in ("id", "project_id", "title", "content_hash", "source", "created_at")} for r in rows
    ]


@router.get("/snapshots/{snapshot_id}")
async def get_snapshot(
    snapshot_id: uuid.UUID, request: Request, user: User = Depends(current_user), db: AsyncSession = Depends(get_db)
):
    snap = await _snapshot(db, snapshot_id, user)
    await audit(db, request, user.id, "assessment.read", "assessment_snapshot", str(snap.id))
    await db.commit()
    return snap


@router.delete("/snapshots/{snapshot_id}", status_code=204)
async def delete_snapshot(
    snapshot_id: uuid.UUID, request: Request, user: User = Depends(current_user), db: AsyncSession = Depends(get_db)
):
    snap = await _snapshot(db, snapshot_id, user, "owner")
    await db.delete(snap)
    await audit(db, request, user.id, "assessment.delete", "assessment_snapshot", str(snapshot_id))
    await db.commit()


@router.get("/snapshots/{snapshot_id}/jobs")
async def list_jobs(snapshot_id: uuid.UUID, user: User = Depends(current_user), db: AsyncSession = Depends(get_db)):
    await _snapshot(db, snapshot_id, user)
    jobs = (
        await db.scalars(
            select(AssessmentJob)
            .where(AssessmentJob.snapshot_id == snapshot_id)
            .order_by(AssessmentJob.created_at.desc())
        )
    ).all()
    return [_job_out(job) for job in jobs]


async def _dispatch(db, job):
    try:
        await get_dispatcher().assessment(job.id)
    except Exception as exc:  # noqa: BLE001 - queue failures must be persisted and visible
        log.error("assessment_dispatch_failed", job_id=str(job.id), error_type=type(exc).__name__)
        job.status, job.error = "failed", "Could not queue assessment. Retry when the worker is available."
        job.attempts += 1
        job.finished_at = datetime.now(UTC)
        await db.commit()


@router.post("/snapshots/{snapshot_id}/jobs", status_code=202)
async def submit(
    snapshot_id: uuid.UUID,
    body: AssessmentIn,
    request: Request,
    user: User = Depends(ai_rate_limit),
    db: AsyncSession = Depends(get_db),
):
    snap = await _snapshot(db, snapshot_id, user, "reviewer")
    if set(body.excluded_segments) - {s["id"] for s in snap.segments}:
        raise HTTPException(422, "Unknown excluded segment")
    if body.comparison:
        if not snap.project_id:
            raise HTTPException(422, "Local comparison requires a project snapshot")
        available = await similarity.available_documents(db, snap.project_id, snap.source)
        selected = {str(doc_id) for doc_id in body.comparison.document_ids}
        if selected - available.keys():
            raise HTTPException(422, "Select only ready, included evidence files from this project, not the input")
        comparison = body.comparison.model_dump(exclude={"document_ids"})
        comparison["documents"] = [
            {"id": key, "filename": doc.filename, "sha256": doc.sha256, "source_id": str(doc.source_id),
             "project_id": str(snap.project_id), "pdf": doc.content_type == "application/pdf"}
            for key, doc in available.items() if key in selected
        ]
        comparison["excluded_documents"] = [key for key in available if key not in selected]
    rubric = DEFAULT_RUBRIC
    if body.rubric_version and body.rubric_version != QUALITY_VERSION:
        stored = await db.scalar(select(QualityRubric).where(QualityRubric.version == body.rubric_version))
        if stored is None:
            raise HTTPException(404, "Rubric version not found")
        rubric = stored.definition
    # Serialize quota/idempotency decisions for concurrent submissions by this user.
    await db.scalar(select(User).where(User.id == user.id).with_for_update())
    count = await db.scalar(
        select(func.count())
        .select_from(AssessmentJob)
        .where(AssessmentJob.user_id == user.id, AssessmentJob.created_at >= datetime.now(UTC) - timedelta(days=1))
    )
    jobs, fresh = [], []
    for engine in body.engines:
        config = body.model_dump(mode="json", exclude={"engines", "rubric_version", "comparison"})
        config["excluded_segments"] = sorted(set(config["excluded_segments"]))
        config["rubric"] = rubric if engine == "quality" else None
        version = INDICATOR_VERSION if engine == "indicators" else QUALITY_VERSION
        if engine == "similarity":
            version = similarity.VERSION
            config["comparison"] = comparison
        key = hashlib.sha256(
            json.dumps([str(snapshot_id), engine, version, config], sort_keys=True).encode()
        ).hexdigest()
        job = await db.scalar(
            select(AssessmentJob).where(AssessmentJob.user_id == user.id, AssessmentJob.request_hash == key)
        )
        if job is None:
            if count + len(fresh) >= settings.assessment_daily_jobs:
                raise HTTPException(429, "Daily assessment limit reached", headers={"Retry-After": "86400"})
            job = AssessmentJob(
                snapshot_id=snapshot_id,
                user_id=user.id,
                engine=engine,
                engine_version=version,
                request_hash=key,
                configuration=config,
                status="queued",
            )
            db.add(job)
            await db.flush()
            fresh.append(job)
            await audit(db, request, user.id, "assessment.submit", "assessment_job", str(job.id), engine=engine)
        jobs.append(job)
    await db.commit()
    for job in fresh:
        await _dispatch(db, job)
    for job in jobs:
        await db.refresh(job)
    return [_job_out(job) for job in jobs]


@router.get("/jobs/{job_id}")
async def get_job(
    job_id: uuid.UUID, request: Request, user: User = Depends(current_user), db: AsyncSession = Depends(get_db)
):
    job, _ = await _job(db, job_id, user)
    await audit(db, request, user.id, "assessment.report_read", "assessment_job", str(job.id))
    await db.commit()
    return _job_out(job)


@router.post("/jobs/{job_id}/cancel")
async def cancel(
    job_id: uuid.UUID, request: Request, user: User = Depends(current_user), db: AsyncSession = Depends(get_db)
):
    job, _ = await _job(db, job_id, user, "reviewer", lock=True)
    if job.status != "queued":
        raise HTTPException(409, "Only queued assessments can be safely cancelled")
    job.status, job.finished_at = "cancelled", datetime.now(UTC)
    await audit(db, request, user.id, "assessment.cancel", "assessment_job", str(job.id))
    await db.commit()
    return _job_out(job)


@router.post("/jobs/{job_id}/retry")
async def retry(
    job_id: uuid.UUID, request: Request, user: User = Depends(ai_rate_limit), db: AsyncSession = Depends(get_db)
):
    job, _ = await _job(db, job_id, user, "reviewer", lock=True)
    stale = job.status in ("running", "queued") and job.updated_at < datetime.now(UTC) - timedelta(minutes=5)
    if job.status not in ("failed", "cancelled") and not stale:
        raise HTTPException(409, "Only failed, cancelled or stalled jobs can be retried")
    if job.attempts >= 3:
        raise HTTPException(409, "Retry limit reached; contact support")
    job.status, job.error, job.progress, job.finished_at = "queued", None, 0, None
    await audit(db, request, user.id, "assessment.retry", "assessment_job", str(job.id))
    await db.commit()
    await _dispatch(db, job)
    await db.refresh(job)
    return _job_out(job)


@router.post("/jobs/{job_id}/feedback", status_code=201)
async def feedback(
    job_id: uuid.UUID,
    body: FeedbackIn,
    request: Request,
    user: User = Depends(current_user),
    db: AsyncSession = Depends(get_db),
):
    job, _ = await _job(db, job_id, user)
    valid = {f["id"] for f in (job.result or {}).get("findings", [])}
    if body.finding_id not in valid:
        raise HTTPException(404, "Finding not found")
    await db.execute(
        insert(AssessmentFeedback)
        .values(
            job_id=job.id,
            user_id=user.id,
            **body.model_dump(),
        )
        .on_conflict_do_update(
            constraint="uq_assessment_feedback",
            set_={"verdict": body.verdict, "comment": body.comment, "updated_at": datetime.now(UTC)},
        )
    )
    await audit(db, request, user.id, "assessment.feedback", "assessment_job", str(job.id), finding=body.finding_id)
    await db.commit()
    return {"saved": True, "used_for_training": False}


@router.get("/jobs/{job_id}/download")
async def download(
    job_id: uuid.UUID,
    request: Request,
    format: Literal["pdf", "docx", "json"] = "pdf",
    user: User = Depends(current_user),
    db: AsyncSession = Depends(get_db),
):
    job, snap = await _job(db, job_id, user)
    if job.status != "succeeded" or job.result is None:
        raise HTTPException(409, "Assessment is not complete")
    data, media_type = await asyncio.to_thread(report_bytes, job, snap, format)
    await audit(db, request, user.id, "assessment.export", "assessment_job", str(job.id), format=format)
    await db.commit()
    return Response(
        data,
        media_type=media_type,
        headers={
            "Content-Disposition": f'attachment; filename="assessment-{job.engine}-{job.id}.{format}"',
            "Cache-Control": "private, no-store",
        },
    )
