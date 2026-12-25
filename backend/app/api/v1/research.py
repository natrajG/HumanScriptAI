import hashlib
import uuid

from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, UploadFile, status
from pydantic import ValidationError
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from app.agents.coverage import CoverageRequest, prepare_report
from app.api.v1 import notebook
from app.core.config import settings
from app.core.db import get_db
from app.core.deps import ai_rate_limit, audit, current_user, load_project
from app.models import AgentRun, ResearchSource, SourceChunk, SourceDocument, User
from app.schemas.api import (
    DiscoveryInputs,
    DocumentOut,
    DocumentPurpose,
    GapUpdate,
    OutlineInputs,
    RunCreate,
    RunOut,
    SearchIn,
    SourceAdd,
    SourceOut,
    SourceUpdate,
)
from app.services import storage
from app.services.academic.library import library_matches
from app.services.academic.search import default_providers_for, federated_search, normalize_doi
from app.services.academic.synthesis import current_evidence
from app.services.dispatch import get_dispatcher
from app.services.documents import InvalidDocument, validate_upload
from app.services.embeddings import EmbeddingError, embed_texts
from app.services.outline_inputs import outline_context

router = APIRouter(tags=["research"])
router.include_router(notebook.router)

RUN_MIN_ROLE = {"discovery": "editor", "outline": "editor", "review": "reviewer", "verify_references": "editor"}


# ------------------------------------------------------------------ search & sources
@router.post("/projects/{project_id}/search")
async def search(project_id: uuid.UUID, body: SearchIn, user: User = Depends(current_user),
                 db: AsyncSession = Depends(get_db)):
    p = await load_project(db, project_id, user)
    if body.library_only:
        async def matches(undated=False):
            stmt = library_matches(p.id, [body.query], None if undated else body.year_from,
                                   None if undated else body.year_to)
            if undated:
                stmt = stmt.where(ResearchSource.year.is_(None))
            sources = (await db.scalars(stmt.limit(body.limit))).all()
            return [{**SourceAdd.model_validate(s, from_attributes=True).model_dump(),
                     "source_id": str(s.id), "in_library": True} for s in sources]

        return {"records": await matches(), "undated": await matches(True) if body.year_from or body.year_to else [],
                "errors": {}, "providers": []}
    providers = body.providers or default_providers_for(p.domain)
    res = await federated_search(body.query, providers, body.limit, body.year_from, body.year_to)
    existing = dict((await db.execute(select(ResearchSource.doi, ResearchSource.id).where(
        ResearchSource.project_id == p.id, ResearchSource.doi.is_not(None)))).all())
    return {**res, "providers": providers, **{
        group: [{**r.to_dict(), "in_library": r.doi in existing, "source_id": existing.get(r.doi)}
                for r in res[group]]
        for group in ("records", "undated")}}


@router.get("/projects/{project_id}/sources", response_model=list[SourceOut])
async def list_sources(project_id: uuid.UUID, included: bool | None = None, user: User = Depends(current_user),
                       db: AsyncSession = Depends(get_db)):
    await load_project(db, project_id, user)
    stmt = select(ResearchSource).where(ResearchSource.project_id == project_id)
    if included is not None:
        stmt = stmt.where(ResearchSource.included.is_(included))
    return (await db.scalars(stmt.order_by(ResearchSource.relevance_score.desc().nulls_last(),
                                           ResearchSource.created_at.desc()))).all()


@router.get("/projects/{project_id}/sources/{source_id}/similar")
async def similar_sources(project_id: uuid.UUID, source_id: uuid.UUID, user: User = Depends(current_user),
                          db: AsyncSession = Depends(get_db)):
    await load_project(db, project_id, user)
    await notebook.check_sources(db, project_id, {source_id})
    focus = aliased(ResearchSource)
    distance = ResearchSource.embedding.cosine_distance(focus.embedding)
    # One focus plus nine neighbours fits a notebook selection. Exclude undefined and nonpositive scores.
    stmt = (select(ResearchSource.id, distance.label("distance"))
            .join(focus, focus.project_id == ResearchSource.project_id)
            .where(focus.project_id == project_id, focus.id == source_id, focus.included.is_(True),
                   ResearchSource.included.is_(True), ResearchSource.id != source_id, distance < 1)
            .order_by(distance, ResearchSource.id).limit(9))
    return [{"source_id": sid, "similarity": 1 - dist} for sid, dist in await db.execute(stmt)]


@router.post("/projects/{project_id}/sources", response_model=SourceOut, status_code=201)
async def add_source(project_id: uuid.UUID, body: SourceAdd, user: User = Depends(current_user),
                     db: AsyncSession = Depends(get_db)):
    p = await load_project(db, project_id, user, "editor")
    doi = normalize_doi(body.doi)
    match = select(ResearchSource).where(ResearchSource.project_id == p.id, ResearchSource.doi == doi)
    if not doi:
        match = match.where(ResearchSource.provider == body.provider, ResearchSource.external_id == body.external_id)
        if not body.external_id:
            match = match.where(ResearchSource.title == body.title, ResearchSource.year == body.year,
                                ResearchSource.authors == body.authors, ResearchSource.url == body.url,
                                ResearchSource.abstract == body.abstract, ResearchSource.venue == body.venue,
                                ResearchSource.pdf_url == body.pdf_url)
    dup = await db.scalar(match)
    if dup:
        if doi:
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
    return [{"index": c.chunk_index, "page": c.page, "text": c.text, "document_id": c.document_id} for c in rows]


# ------------------------------------------------------------------ documents
@router.post("/projects/{project_id}/documents", response_model=DocumentOut, status_code=202)
async def upload_document(project_id: uuid.UUID, request: Request, file: UploadFile = File(...),
                          purpose: DocumentPurpose | None = Form(None),
                          is_style_reference: bool = Form(False), style_consent: bool = Form(False),
                          user: User = Depends(current_user), db: AsyncSession = Depends(get_db)):
    p = await load_project(db, project_id, user, "editor")
    purpose = purpose or ("style" if is_style_reference else "evidence")
    if is_style_reference and purpose != "style":
        raise HTTPException(422, "Style references cannot have another document purpose")
    is_style_reference = purpose == "style"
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
                                                       SourceDocument.purpose == purpose,
                                                       SourceDocument.status != "failed"))
    if dup:
        return dup  # idempotent upload
    doc_id = uuid.uuid4()
    key = f"documents/{p.id}/{doc_id}"
    await storage.put_bytes(key, data, ctype)
    safe_name = "".join(c for c in (file.filename or "upload") if c.isprintable())[:250]
    doc = SourceDocument(id=doc_id, project_id=p.id, uploaded_by=user.id, filename=safe_name, content_type=ctype,
                         size_bytes=len(data), sha256=digest, storage_key=key, is_style_reference=is_style_reference,
                         purpose=purpose, style_consent=style_consent)
    db.add(doc)
    await audit(db, request, user.id, "document.upload", "document", str(doc_id), style_reference=is_style_reference,
                style_consent=style_consent, purpose=purpose)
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
    coverage = None
    if body.workflow == "review" and body.params:
        try:
            coverage = CoverageRequest.model_validate(body.params)
        except ValidationError as exc:
            raise HTTPException(422, exc.errors()[0]["msg"]) from exc
        body.params = coverage.model_dump(mode="json", exclude_defaults=True)
    if body.workflow == "discovery":
        try:
            scope = DiscoveryInputs.model_validate(body.params)
        except ValidationError as exc:
            raise HTTPException(422, exc.errors()[0]["msg"]) from exc
        if scope.providers is None:
            scope.providers = [] if scope.library_only else default_providers_for(p.domain)
        body.params = scope.model_dump()
    if body.workflow == "outline":
        try:
            inputs = OutlineInputs.model_validate(body.params)
            await outline_context(db, p.id, inputs)
        except ValidationError as exc:
            raise HTTPException(422, exc.errors()[0]["msg"]) from exc
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc
        body.params = inputs.model_dump(mode="json", exclude_defaults=True)
    if body.idempotency_key:
        existing = await db.scalar(select(AgentRun).where(AgentRun.project_id == p.id,
                                                          AgentRun.idempotency_key == body.idempotency_key))
        if existing:
            if body.workflow == "review" and (existing.workflow != body.workflow or existing.params != body.params):
                raise HTTPException(409, "This request key already belongs to a different review")
            if body.workflow == "discovery" and (existing.workflow != body.workflow or existing.params != body.params):
                raise HTTPException(409, "This request key already belongs to a different search")
            return existing
    active = await db.scalar(select(AgentRun).where(AgentRun.project_id == p.id, AgentRun.workflow == body.workflow,
                                                    AgentRun.status.in_(("queued", "running"))))
    if active:
        if body.workflow == "review" and active.params != body.params:
            raise HTTPException(409, "Another review is already running")
        if body.workflow == "discovery" and active.params != body.params:
            raise HTTPException(409, "Discovery with a different search scope is already running")
        if body.workflow == "outline" and active.params != body.params:
            raise HTTPException(409, "An outline with different inputs is already running")
        return active  # avoid duplicate concurrent workflows of the same kind
    queued = await db.scalar(select(func.count()).where(AgentRun.user_id == user.id,
                                                        AgentRun.status.in_(("queued", "running"))))
    if queued and queued >= 5:
        raise HTTPException(429, "Too many workflows in progress; wait for some to finish")
    run = AgentRun(project_id=p.id, user_id=user.id, workflow=body.workflow, params=body.params,
                   idempotency_key=body.idempotency_key, progress=[])
    if coverage:
        try:
            report = await prepare_report(db, p, user.id, coverage)
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc
        run.result = {"review_id": str(report.id)}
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
    matrix, gaps, sources = await current_evidence(db, p)
    rows = [{"source_id": str(s.id), "title": s.title, "authors": s.authors, "year": s.year, "venue": s.venue,
             "doi": s.doi, "url": s.url, "pdf_url": s.pdf_url, "abstract": (s.abstract or "")[:1800],
             "themes": s.themes, **{k: s.analysis.get(k) for k in (
                 "problem", "methodology", "dataset", "findings", "limitations", "relevance")},
             "analysis_basis": s.analysis.get("basis")} for s in sources]
    return {"matrix": matrix, "rows": rows, "gaps": gaps}


@router.patch("/projects/{project_id}/gaps/{index}")
async def update_gap(project_id: uuid.UUID, index: int, body: GapUpdate, user: User = Depends(current_user),
                     db: AsyncSession = Depends(get_db)):
    p = await load_project(db, project_id, user, "editor")
    await db.refresh(p, with_for_update=True)
    gaps = list(p.research_gaps or [])
    if not 0 <= index < len(gaps):
        raise HTTPException(404, "Gap not found")
    if body.gap_id and str(body.gap_id) != gaps[index].get("id"):
        raise HTTPException(409, "The gap list changed. Reload before deciding.")
    decision = body.status
    if decision is None and body.author_validated is not None:
        decision = "accepted" if body.author_validated else "hypothesis"
    if decision == "accepted":
        _, current, _ = await current_evidence(db, p)
        if not current[index]["available"]:
            raise HTTPException(409, "Restore the supporting sources or rerun discovery before accepting.")
    if decision:
        gaps[index] = {**gaps[index], "status": decision, "author_validated": decision == "accepted"}
    if "notes" in body.model_fields_set:
        gaps[index] = {**gaps[index], "notes": body.notes}
    p.research_gaps = gaps
    await db.commit()
    return gaps[index]
