import hashlib
import uuid

from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, UploadFile, status
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.db import get_db
from app.core.deps import ai_rate_limit, audit, current_user, load_project
from app.models import AgentRun, ResearchSource, SourceChunk, SourceDocument, User
from app.schemas.api import (
    DocumentOut,
    GapUpdate,
    RunCreate,
    RunOut,
    SearchIn,
    SourceAdd,
    SourceOut,
    SourceUpdate,
)
from app.services import storage
from app.services.academic.search import default_providers_for, federated_search, normalize_doi
from app.services.dispatch import get_dispatcher
from app.services.documents import InvalidDocument, validate_upload
from app.services.embeddings import EmbeddingError, embed_texts

router = APIRouter(tags=["research"])

RUN_MIN_ROLE = {"discovery": "editor", "outline": "editor", "review": "reviewer", "verify_references": "editor"}


# ------------------------------------------------------------------ search & sources
@router.post("/projects/{project_id}/search")
async def search(project_id: uuid.UUID, body: SearchIn, user: User = Depends(current_user),
                 db: AsyncSession = Depends(get_db)):
    p = await load_project(db, project_id, user)
    res = await federated_search(body.query, body.providers or default_providers_for(p.domain), body.limit)
    existing = set((await db.scalars(select(ResearchSource.doi).where(
        ResearchSource.project_id == p.id, ResearchSource.doi.is_not(None)))).all())
    return {"records": [{**r.to_dict(), "in_library": bool(r.doi and r.doi in existing)} for r in res["records"]],
            "errors": res["errors"]}


@router.get("/projects/{project_id}/sources", response_model=list[SourceOut])
async def list_sources(project_id: uuid.UUID, included: bool | None = None, user: User = Depends(current_user),
                       db: AsyncSession = Depends(get_db)):
    await load_project(db, project_id, user)
    stmt = select(ResearchSource).where(ResearchSource.project_id == project_id)
    if included is not None:
        stmt = stmt.where(ResearchSource.included.is_(included))
    return (await db.scalars(stmt.order_by(ResearchSource.relevance_score.desc().nulls_last(),
                                           ResearchSource.created_at.desc()))).all()


@router.post("/projects/{project_id}/sources", response_model=SourceOut, status_code=201)
async def add_source(project_id: uuid.UUID, body: SourceAdd, user: User = Depends(current_user),
                     db: AsyncSession = Depends(get_db)):
    p = await load_project(db, project_id, user, "editor")
    doi = normalize_doi(body.doi)
    if doi:
        dup = await db.scalar(select(ResearchSource).where(ResearchSource.project_id == p.id,
                                                           ResearchSource.doi == doi))
        if dup:
            dup.included = True
            await db.commit()
            return dup
    extra = {k: v for k, v in body.model_dump(include={"volume", "issue", "pages", "publisher", "entry_type"}).items()
             if v}
    src = ResearchSource(project_id=p.id, provider=body.provider, external_id=body.external_id, doi=doi,
                         title=body.title, authors=body.authors, year=body.year, venue=body.venue,
                         abstract=body.abstract, url=body.url, pdf_url=body.pdf_url,
                         citation_count=body.citation_count, included=True, extra=extra)
    try:
        src.embedding = (await embed_texts([f"{src.title}. {src.abstract or ''}"]))[0]
    except EmbeddingError:
        pass  # embeddings are backfilled by the discovery workflow
    db.add(src)
    await db.commit()
    await db.refresh(src)
    return src


@router.patch("/sources/{source_id}", response_model=SourceOut)
async def update_source(source_id: uuid.UUID, body: SourceUpdate, user: User = Depends(current_user),
                        db: AsyncSession = Depends(get_db)):
    src = await db.get(ResearchSource, source_id)
    if src is None:
        raise HTTPException(404, "Source not found")
    await load_project(db, src.project_id, user, "editor")
    for k, v in body.model_dump(exclude_unset=True).items():
        setattr(src, k, v)
    await db.commit()
    await db.refresh(src)
    return src


@router.delete("/sources/{source_id}", status_code=204)
async def delete_source(source_id: uuid.UUID, user: User = Depends(current_user), db: AsyncSession = Depends(get_db)):
    src = await db.get(ResearchSource, source_id)
    if src is None:
        raise HTTPException(404, "Source not found")
    await load_project(db, src.project_id, user, "editor")
    from sqlalchemy import delete

    await db.execute(delete(ResearchSource).where(ResearchSource.id == source_id))
    await db.commit()


@router.get("/sources/{source_id}/passages")
async def source_passages(source_id: uuid.UUID, limit: int = 50, user: User = Depends(current_user),
                          db: AsyncSession = Depends(get_db)):
    src = await db.get(ResearchSource, source_id)
    if src is None:
        raise HTTPException(404, "Source not found")
    await load_project(db, src.project_id, user)
    rows = (await db.scalars(select(SourceChunk).where(SourceChunk.source_id == source_id)
                             .order_by(SourceChunk.chunk_index).limit(min(limit, 500)))).all()
    return [{"index": c.chunk_index, "page": c.page, "text": c.text} for c in rows]


# ------------------------------------------------------------------ documents
@router.post("/projects/{project_id}/documents", response_model=DocumentOut, status_code=202)
async def upload_document(project_id: uuid.UUID, request: Request, file: UploadFile = File(...),
                          is_style_reference: bool = Form(False), style_consent: bool = Form(False),
                          user: User = Depends(current_user), db: AsyncSession = Depends(get_db)):
    p = await load_project(db, project_id, user, "editor")
    if is_style_reference and not style_consent:
        raise HTTPException(400, "Style references require explicit author consent (style_consent=true)")
    limit = settings.max_upload_mb * 1024 * 1024
    data = await file.read(limit + 1)
    if len(data) > limit:
        raise HTTPException(status.HTTP_413_REQUEST_ENTITY_TOO_LARGE, f"File exceeds {settings.max_upload_mb} MB")
    try:
        ctype = validate_upload(file.filename or "upload", file.content_type or "", data, settings.max_upload_mb)
    except InvalidDocument as e:
        raise HTTPException(status.HTTP_415_UNSUPPORTED_MEDIA_TYPE, str(e)) from None
    digest = hashlib.sha256(data).hexdigest()
    dup = await db.scalar(select(SourceDocument).where(SourceDocument.project_id == p.id,
                                                       SourceDocument.sha256 == digest,
                                                       SourceDocument.is_style_reference.is_(is_style_reference)))
    if dup and dup.status != "failed":
        return dup  # idempotent upload
    doc_id = uuid.uuid4()
    key = f"documents/{p.id}/{doc_id}"
    await storage.put_bytes(key, data, ctype)
    safe_name = "".join(c for c in (file.filename or "upload") if c.isprintable())[:250]
    doc = SourceDocument(id=doc_id, project_id=p.id, uploaded_by=user.id, filename=safe_name, content_type=ctype,
                         size_bytes=len(data), sha256=digest, storage_key=key, is_style_reference=is_style_reference,
                         style_consent=style_consent)
    db.add(doc)
    await audit(db, request, user.id, "document.upload", "document", str(doc_id), style_reference=is_style_reference,
                style_consent=style_consent)
    await db.commit()
    await db.refresh(doc)
    await get_dispatcher().document(doc.id)
    return doc


@router.get("/projects/{project_id}/documents", response_model=list[DocumentOut])
async def list_documents(project_id: uuid.UUID, user: User = Depends(current_user), db: AsyncSession = Depends(get_db)):
    await load_project(db, project_id, user)
    return (await db.scalars(select(SourceDocument).where(SourceDocument.project_id == project_id)
                             .order_by(SourceDocument.created_at.desc()))).all()


@router.delete("/documents/{document_id}", status_code=204)
async def delete_document(document_id: uuid.UUID, request: Request, user: User = Depends(current_user),
                          db: AsyncSession = Depends(get_db)):
    doc = await db.get(SourceDocument, document_id)
    if doc is None:
        raise HTTPException(404, "Document not found")
    p = await load_project(db, doc.project_id, user, "editor")
    key = doc.storage_key
    if doc.is_style_reference:
        learned_from = [x for x in (p.voice_profile or {}).get("learned_from", []) if x != str(doc.id)]
        vp = {**(p.voice_profile or {}), "learned_from": learned_from}
        if not learned_from:
            vp.pop("learned", None)  # consent withdrawn: forget the learned style
        p.voice_profile = vp
    from sqlalchemy import delete

    await db.execute(delete(SourceDocument).where(SourceDocument.id == document_id))
    await audit(db, request, user.id, "document.delete", "document", str(document_id))
    await db.commit()
    try:
        await storage.delete(key)
    except Exception:  # noqa: BLE001
        pass


@router.post("/documents/{document_id}/reprocess", response_model=DocumentOut, status_code=202)
async def reprocess_document(document_id: uuid.UUID, user: User = Depends(current_user),
                             db: AsyncSession = Depends(get_db)):
    doc = await db.get(SourceDocument, document_id)
    if doc is None:
        raise HTTPException(404, "Document not found")
    await load_project(db, doc.project_id, user, "editor")
    doc.status, doc.error = "pending", None
    await db.commit()
    await get_dispatcher().document(doc.id)
    await db.refresh(doc)
    return doc


# ------------------------------------------------------------------ workflow runs
@router.post("/projects/{project_id}/runs", response_model=RunOut, status_code=202)
async def create_run(project_id: uuid.UUID, body: RunCreate, request: Request, user: User = Depends(ai_rate_limit),
                     db: AsyncSession = Depends(get_db)):
    p = await load_project(db, project_id, user, RUN_MIN_ROLE[body.workflow])
    if body.idempotency_key:
        existing = await db.scalar(select(AgentRun).where(AgentRun.project_id == p.id,
                                                          AgentRun.idempotency_key == body.idempotency_key))
        if existing:
            return existing
    active = await db.scalar(select(AgentRun).where(AgentRun.project_id == p.id, AgentRun.workflow == body.workflow,
                                                    AgentRun.status.in_(("queued", "running"))))
    if active:
        return active  # avoid duplicate concurrent workflows of the same kind
    queued = await db.scalar(select(func.count()).where(AgentRun.user_id == user.id,
                                                        AgentRun.status.in_(("queued", "running"))))
    if queued and queued >= 5:
        raise HTTPException(429, "Too many workflows in progress; wait for some to finish")
    run = AgentRun(project_id=p.id, user_id=user.id, workflow=body.workflow, params=body.params,
                   idempotency_key=body.idempotency_key, progress=[])
    db.add(run)
    await audit(db, request, user.id, f"run.{body.workflow}", "project", str(p.id))
    await db.commit()
    await db.refresh(run)
    await get_dispatcher().workflow(run.id, body.priority)
    return run


@router.get("/projects/{project_id}/runs", response_model=list[RunOut])
async def list_runs(project_id: uuid.UUID, workflow: str | None = None, limit: int = 20,
                    user: User = Depends(current_user), db: AsyncSession = Depends(get_db)):
    await load_project(db, project_id, user)
    stmt = select(AgentRun).where(AgentRun.project_id == project_id)
    if workflow:
        stmt = stmt.where(AgentRun.workflow == workflow)
    return (await db.scalars(stmt.order_by(AgentRun.created_at.desc()).limit(min(limit, 100)))).all()


@router.get("/runs/{run_id}", response_model=RunOut)
async def get_run(run_id: uuid.UUID, user: User = Depends(current_user), db: AsyncSession = Depends(get_db)):
    run = await db.get(AgentRun, run_id)
    if run is None:
        raise HTTPException(404, "Run not found")
    await load_project(db, run.project_id, user)
    return run


# ------------------------------------------------------------------ literature matrix & gaps
@router.get("/projects/{project_id}/literature")
async def literature(project_id: uuid.UUID, user: User = Depends(current_user), db: AsyncSession = Depends(get_db)):
    p = await load_project(db, project_id, user)
    sources = (await db.scalars(select(ResearchSource).where(ResearchSource.project_id == p.id,
                                                             ResearchSource.included.is_(True)))).all()
    rows = [{"source_id": str(s.id), "title": s.title, "authors": s.authors, "year": s.year, "venue": s.venue,
             "doi": s.doi, "url": s.url, "themes": s.themes, **{k: s.analysis.get(k) for k in (
                 "problem", "methodology", "dataset", "findings", "limitations", "relevance")},
             "analysis_basis": s.analysis.get("basis")} for s in sources]
    return {"matrix": p.literature_matrix or {}, "rows": rows, "gaps": p.research_gaps or []}


@router.patch("/projects/{project_id}/gaps/{index}")
async def update_gap(project_id: uuid.UUID, index: int, body: GapUpdate, user: User = Depends(current_user),
                     db: AsyncSession = Depends(get_db)):
    p = await load_project(db, project_id, user, "editor")
    gaps = list(p.research_gaps or [])
    if not 0 <= index < len(gaps):
        raise HTTPException(404, "Gap not found")
    gaps[index] = {**gaps[index], **body.model_dump(exclude_unset=True)}
    p.research_gaps = gaps
    await db.commit()
    return gaps[index]
