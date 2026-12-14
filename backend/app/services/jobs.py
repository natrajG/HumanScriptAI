"""Background job implementations (pure async functions; Celery tasks are thin wrappers)."""

from __future__ import annotations

import hashlib
import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.agents.discovery import discovery_graph
from app.agents.outline import outline_graph
from app.agents.review import review_graph
from app.agents.runtime import Deps
from app.core.logging import get_logger
from app.core.metrics import TASKS
from app.models import (
    AgentRun,
    AIGenerationLog,
    DocumentExport,
    ProjectAuthor,
    Reference,
    ResearchProject,
    ResearchSection,
    ResearchSource,
    SourceChunk,
    SourceDocument,
)
from app.services import storage
from app.services.academic.search import fetch_by_doi
from app.services.citations.formatting import verify_reference
from app.services.documents import chunk_pages, extract_pages, find_doi, guess_title
from app.services.embeddings import EmbeddingError, embed_texts
from app.services.export.exporters import EXPORTERS, AuthorInfo, PaperDoc, SectionDoc
from app.services.export.templates import get_template
from app.services.quality.metrics import learn_voice

log = get_logger(__name__)


async def process_document(db: AsyncSession, document_id: uuid.UUID) -> None:
    doc = await db.get(SourceDocument, document_id)
    if doc is None or doc.status == "ready":
        return  # idempotent
    doc.status = "processing"
    await db.commit()
    try:
        data = await storage.get_bytes(doc.storage_key)
        pages = extract_pages(data, doc.content_type)
        doc.page_count = len(pages)
        if not any(p.text for p in pages):
            raise ValueError("No extractable text (scanned PDF?). OCR is not enabled.")
        project = await db.get(ResearchProject, doc.project_id)
        if doc.is_style_reference:
            if doc.style_consent:
                learned = learn_voice([p.text for p in pages])
                project.voice_profile = {**(project.voice_profile or {}), "learned": learned,
                                         "learned_from": [*((project.voice_profile or {}).get("learned_from", [])),
                                                          str(doc.id)]}
            doc.status = "ready"
            await db.commit()
            return
        if doc.source_id is None:
            doi = find_doi(pages)
            meta = await fetch_by_doi(doi) if doi else None
            src = ResearchSource(
                project_id=doc.project_id, provider="upload",
                title=(meta.title if meta else None) or guess_title(pages) or doc.filename,
                authors=meta.authors if meta else [], year=meta.year if meta else None,
                venue=meta.venue if meta else None, doi=meta.doi if meta else None, url=meta.url if meta else None,
                abstract=(meta.abstract if meta and meta.abstract else " ".join(pages[0].text.split()[:250])),
                included=True,
                extra={"document_id": str(doc.id), "metadata_verified": bool(meta),
                       **({k: getattr(meta, k) for k in ("volume", "issue", "pages", "publisher", "entry_type")
                           if getattr(meta, k)} if meta else {})},
            )
            if src.doi:
                dup = await db.scalar(select(ResearchSource).where(ResearchSource.project_id == doc.project_id,
                                                                   ResearchSource.doi == src.doi))
                if dup:
                    src = dup
                    src.included = True
            if src.id is None:
                db.add(src)
            await db.flush()
            doc.source_id = src.id
        await db.execute(delete(SourceChunk).where(SourceChunk.document_id == doc.id))
        chunks = chunk_pages(pages)
        try:
            vectors = await embed_texts([c.text for c in chunks])
        except EmbeddingError as e:
            log.warning("chunks_without_embeddings", error=str(e))
            vectors = [None] * len(chunks)
        for c, v in zip(chunks, vectors, strict=True):
            db.add(SourceChunk(project_id=doc.project_id, document_id=doc.id, source_id=doc.source_id,
                               chunk_index=c.index, page=c.page, text=c.text, embedding=v))
        doc.status = "ready"
        doc.error = None
        await db.commit()
        TASKS.labels(task="process_document", status="success").inc()
    except Exception as e:
        await db.rollback()
        doc = await db.get(SourceDocument, document_id)
        doc.status = "failed"
        doc.error = str(e)[:1000]
        await db.commit()
        TASKS.labels(task="process_document", status="failed").inc()
        log.exception("process_document_failed", document_id=str(document_id))


async def verify_one(ref: Reference) -> str:
    """Verify one reference against Crossref/OpenAlex; only fills *missing* fields from verified matches."""
    try:
        res = await verify_reference(ref.title, ref.authors, ref.year, ref.doi)
    except Exception as e:  # noqa: BLE001 - network failure: leave status, report
        ref.verification_details = {"error": str(e)[:300], "checked_at": datetime.now(UTC).isoformat()}
        return "error"
    ref.verification_status = res.status
    ref.verification_details = res.details
    ref.verified_at = datetime.now(UTC)
    if res.record and res.status == "verified":
        for f in ("volume", "issue", "pages", "publisher", "venue"):
            if not getattr(ref, f) and getattr(res.record, f):
                setattr(ref, f, getattr(res.record, f))
        if not ref.doi and res.record.doi:
            ref.doi = res.record.doi
    return res.status


async def verify_project_references(db: AsyncSession, project_id: uuid.UUID, only_unverified: bool = True) -> dict:
    q = select(Reference).where(Reference.project_id == project_id)
    if only_unverified:
        q = q.where(Reference.verification_status.in_(("unverified", "not_found")))
    refs = (await db.scalars(q)).all()
    counts: dict[str, int] = {}
    for r in refs:
        status = await verify_one(r)
        counts[status] = counts.get(status, 0) + 1
        await db.commit()
    return {"checked": len(refs), **counts}


async def run_workflow(sessionmaker: async_sessionmaker[AsyncSession], run_id: uuid.UUID) -> None:
    async with sessionmaker() as db:
        run = await db.get(AgentRun, run_id)
        if run is None or run.status == "succeeded":
            return  # idempotent
        if run.status == "running" and run.updated_at > datetime.now(UTC) - timedelta(hours=1):
            return  # being handled by another worker (stale runs older than 1h are retried)
        run.status = "running"
        run.attempts += 1
        await db.commit()
        project = await db.get(ResearchProject, run.project_id)
        deps = Deps(db=db, project=project, user_id=run.user_id, run=run, session_factory=sessionmaker)
        cfg = {"configurable": {"deps": deps}, "recursion_limit": 50}
        try:
            if run.workflow == "discovery":
                out = await discovery_graph.ainvoke({
                    "queries": run.params.get("queries") or [], "providers": run.params.get("providers") or [],
                    "per_provider": int(run.params.get("per_provider", 6)),
                    "max_analyze": int(run.params.get("max_analyze", 12)),
                }, cfg)
                result = {"records_found": len(out.get("records", [])),
                          "new_sources": len(out.get("new_source_ids", [])),
                          "analyzed": out.get("analyzed", 0), "gaps": len(out.get("gaps", [])),
                          "search_errors": out.get("search_errors", {}), "queries": out.get("queries", [])}
            elif run.workflow == "outline":
                await outline_graph.ainvoke({}, cfg)
                result = {"ok": True}
            elif run.workflow == "review":
                out = await review_graph.ainvoke({"scores": {}, "details": {}, "issues": []}, cfg)
                result = {"scores": out.get("scores", {}), "review_id": out.get("details", {}).get("review_id")}
            elif run.workflow == "verify_references":
                result = await verify_project_references(db, project.id, run.params.get("only_unverified", True))
            else:
                raise ValueError(f"Unknown workflow {run.workflow}")
            run = await db.get(AgentRun, run_id)
            await db.refresh(run)
            run.status, run.result, run.finished_at = "succeeded", result, datetime.now(UTC)
            await db.commit()
            TASKS.labels(task=f"workflow_{run.workflow}", status="success").inc()
        except Exception as e:
            await db.rollback()
            run = await db.get(AgentRun, run_id)
            run.status, run.error, run.finished_at = "failed", str(e)[:2000], datetime.now(UTC)
            await db.commit()
            TASKS.labels(task=f"workflow_{run.workflow}", status="failed").inc()
            log.exception("workflow_failed", run_id=str(run_id))


async def ai_disclosure_text(db: AsyncSession, project_id: uuid.UUID) -> str | None:
    logs = (await db.scalars(select(AIGenerationLog).where(AIGenerationLog.project_id == project_id,
                                                           AIGenerationLog.status == "success"))).all()
    if not logs:
        return None
    accepted = [lg for lg in logs if lg.author_decision in ("accepted", "modified")]
    sections = {lg.section_id for lg in accepted if lg.section_id}
    names = []
    if sections:
        names = [s.title for s in (await db.scalars(select(ResearchSection).where(
            ResearchSection.id.in_(sections)))).all()]
    models = sorted({f"{lg.provider}:{lg.model}" for lg in logs if lg.provider != "none"})
    text = ("The authors used AI assistance provided by the HumanScriptAI platform (models: "
            f"{', '.join(models)}) for literature screening, structural planning and quality review")
    if names:
        text += f", and to draft or edit text in the following sections: {', '.join(names)}"
    text += (". All AI-assisted content was reviewed, edited and approved by the authors, who take full "
             "responsibility for the content of this publication. All references were checked against "
             "bibliographic databases.")
    return text


async def build_paper_doc(db: AsyncSession, project_id: uuid.UUID, include_disclosure: bool = True) -> PaperDoc:
    project = await db.get(ResearchProject, project_id)
    sections = (await db.scalars(select(ResearchSection).where(ResearchSection.project_id == project_id)
                                 .order_by(ResearchSection.position))).all()
    authors = (await db.scalars(select(ProjectAuthor).where(ProjectAuthor.project_id == project_id)
                                .order_by(ProjectAuthor.position))).all()
    refs = (await db.scalars(select(Reference).where(Reference.project_id == project_id))).all()
    abstract = next((s for s in sections if s.key == "abstract"), None)
    body = [SectionDoc(s.key, s.title, s.content_html) for s in sections
            if s.key not in ("abstract", "keywords", "references") and s.content_text.strip()]
    tpl = get_template(project.template)
    return PaperDoc(
        title=project.title, authors=[AuthorInfo(a.name, a.affiliation, a.email) for a in authors],
        abstract_html=abstract.content_html if abstract else "", keywords=project.keywords or [],
        sections=body, references=list(refs), template_key=tpl.key, citation_style=project.citation_style,
        ai_disclosure=await ai_disclosure_text(db, project_id) if include_disclosure else None,
    )


async def run_export(db: AsyncSession, export_id: uuid.UUID) -> None:
    exp = await db.get(DocumentExport, export_id)
    if exp is None or exp.status == "ready":
        return
    exp.status = "processing"
    await db.commit()
    try:
        doc = await build_paper_doc(db, exp.project_id)
        if exp.template:
            doc.template_key = exp.template
            doc.template = get_template(exp.template)
        fn, ext, ctype = EXPORTERS[exp.format]
        data = fn(doc)
        safe = "".join(c if c.isalnum() else "_" for c in doc.title)[:60].strip("_") or "paper"
        key = f"exports/{exp.project_id}/{exp.id}.{ext}"
        await storage.put_bytes(key, data, ctype)
        exp.storage_key, exp.filename, exp.status = key, f"{safe}.{ext}", "ready"
        exp.warnings = doc.warnings + [f"sha256:{hashlib.sha256(data).hexdigest()[:16]}"]
        await db.commit()
        TASKS.labels(task="export", status="success").inc()
    except Exception as e:
        await db.rollback()
        exp = await db.get(DocumentExport, export_id)
        exp.status, exp.error = "failed", str(e)[:1000]
        await db.commit()
        TASKS.labels(task="export", status="failed").inc()
        log.exception("export_failed", export_id=str(export_id))
