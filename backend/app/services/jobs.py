"""Background job implementations (pure async functions; Celery tasks are thin wrappers)."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.agents.coverage import ordered_sections, run_coverage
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
    WritingReview,
)
from app.schemas.api import DiscoveryInputs, OutlineInputs
from app.services import storage
from app.services.academic.search import default_providers_for, fetch_by_doi
from app.services.assets import PLACEMENT, load_visuals
from app.services.citations.formatting import verify_reference
from app.services.dispatch import get_dispatcher
from app.services.documents import chunk_pages, extract_pages, find_doi, guess_title
from app.services.embeddings import EmbeddingError, embed_texts
from app.services.export.exporters import EXPORTERS, AuthorInfo, PaperDoc, SectionDoc
from app.services.export.templates import get_template
from app.services.outline_inputs import extract_inputs, outline_context
from app.services.quality.metrics import learn_voice
from app.services.section_tree import MANUAL_LISTS, UNNUMBERED
from app.services.submission import check_manuscript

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
        if not any(p.text.strip() for p in pages):
            raise ValueError("No extractable text (scanned PDF?). OCR is not enabled.")
        if doc.purpose in ("notes", "guidelines", "draft"):
            doc.outline_data = extract_inputs(pages, doc.purpose) if doc.purpose != "draft" else None
            doc.status, doc.error = "ready", None
            await db.commit()
            return
        project = await db.get(ResearchProject, doc.project_id)
        if doc.is_style_reference or doc.purpose == "style":
            if doc.style_consent:
                learned = learn_voice([p.text for p in pages])
                project.voice_profile = {**(project.voice_profile or {}), "learned": learned,
                                         "learned_from": [*((project.voice_profile or {}).get("learned_from", [])),
                                                          str(doc.id)]}
            doc.status = "ready"
            await db.commit()
            return
        if doc.purpose != "evidence":
            raise ValueError("Unknown document purpose")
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
        else:
            src = await db.get(ResearchSource, doc.source_id)
            if src is None or src.project_id != doc.project_id:
                raise ValueError("Document source unavailable in this project")
        await db.execute(delete(SourceChunk).where(SourceChunk.document_id == doc.id))
        chunks = chunk_pages(pages)
        try:
            texts = [c.text for c in chunks]
            if src.embedding is None:
                texts.append(f"{src.title}. {src.abstract or ''}")
            vectors = await embed_texts(texts)
            if src.embedding is None:
                src.embedding = vectors.pop()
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


async def run_workflow(sessionmaker: async_sessionmaker[AsyncSession], run_id: uuid.UUID) -> bool | None:
    async with sessionmaker() as db:
        run = await db.get(AgentRun, run_id, with_for_update=True)
        if run is None or run.status == "succeeded":
            return  # idempotent
        coverage = run.workflow == "review" and run.params.get("mode") == "coverage"
        if coverage and run.status == "failed":
            return  # retries create a separate report
        if run.status == "running" and run.updated_at > datetime.now(UTC) - timedelta(hours=1):
            if coverage:
                return False  # redelivery must wait for the previous worker's lease
            return  # being handled by another worker (stale runs older than 1h are retried)
        run.status = "running"
        run.attempts += 1
        await db.commit()
        project = await db.get(ResearchProject, run.project_id)
        deps = Deps(db=db, project=project, user_id=run.user_id, run=run, session_factory=sessionmaker)
        cfg = {"configurable": {"deps": deps}, "recursion_limit": 50}
        try:
            if run.workflow == "discovery":
                scope = DiscoveryInputs.model_validate(run.params)
                if scope.providers is None:
                    scope.providers = [] if scope.library_only else default_providers_for(project.domain)
                out = await discovery_graph.ainvoke(scope.model_dump(), cfg)
                result = {"records_found": len(out["source_ids"] if scope.library_only else out["records"]),
                          "source_ids": out["source_ids"], "synthesis_source_ids": out["matrix"].get("source_ids", []),
                          "analyzed_source_ids": out["analyzed_source_ids"],
                          "providers": scope.providers, "library_only": scope.library_only,
                          "year_from": scope.year_from, "year_to": scope.year_to,
                          "searches": out.get("searches", []), "undated_count": out["undated_count"],
                          "new_sources": len(out.get("new_source_ids", [])),
                          "analyzed": out.get("analyzed", 0), "gaps": len(out.get("gaps", [])),
                          "search_errors": out.get("search_errors", {}), "queries": out.get("queries", [])}
                if result["search_errors"]:
                    await deps.progress("provider_errors", "Failed searches: " + ", ".join(result["search_errors"]))
                if out.get("searches") and all(len(s["errors"]) == len(scope.providers) for s in out["searches"]):
                    run.result = result
                    await db.commit()
                    raise ValueError("All scholarly providers failed. Retry or search the project library.")
            elif run.workflow == "outline":
                inputs = OutlineInputs.model_validate(run.params)
                context = await outline_context(db, project.id, inputs)
                out = await outline_graph.ainvoke({"context": context}, cfg)
                result = {"proposal": out["proposal"]} if project.paper_type == "thesis" else {"ok": True}
            elif coverage:
                result = await run_coverage(deps, uuid.UUID(run.result["review_id"]))
                if result is None:
                    run.status = "queued"
                    await db.commit()
                    await get_dispatcher().workflow(run_id)
                    return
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
            if coverage and run.result.get("review_id"):
                report = await db.get(WritingReview, uuid.UUID(run.result["review_id"]))
                if report and report.project_id == run.project_id and report.metrics["status"] == "pending":
                    report.metrics = {**report.metrics, "status": "interrupted"}
                    report.summary = "Interrupted. Completed batches saved."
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
    tools = f" ({', '.join(models)})" if models else ""
    text = f"HumanScriptAI recorded AI assistance{tools} during preparation of this manuscript."
    if names:
        text += f" AI suggestions were accepted or modified in: {', '.join(sorted(names))}."
    return text


async def build_paper_doc(db: AsyncSession, project_id: uuid.UUID, include_disclosure: bool = True) -> PaperDoc:
    doc, _ = await manuscript_snapshot(db, project_id, include_disclosure=include_disclosure)
    return doc


async def manuscript_snapshot(db: AsyncSession, project_id: uuid.UUID, *, include_disclosure: bool = True,
                              handoff: bool = False) -> tuple[PaperDoc, dict]:
    project = await db.get(ResearchProject, project_id)
    entries = await ordered_sections(db, project)
    sections = [e.section for e in entries]
    authors = (await db.scalars(select(ProjectAuthor).where(ProjectAuthor.project_id == project_id)
                                .order_by(ProjectAuthor.position, ProjectAuthor.id))).all()
    if handoff:
        authors = [a for a in authors if a.role in ("owner", "editor")]
    refs_query = select(Reference).where(Reference.project_id == project_id)
    if project.paper_type == "thesis" or handoff:
        refs_query = refs_query.order_by(Reference.cite_key)
    refs = list(await db.scalars(refs_query))
    abstract = next((s for s in sections if s.key == "abstract"), None)
    bibliography = next((s for s in sections if s.key == "references"), None)
    thesis = project.paper_type == "thesis"
    tpl = get_template(project.template)
    if thesis != (tpl.key == "thesis"):
        raise ValueError("Saved manuscript layout does not match the project type")
    body = [SectionDoc(e.section.key, e.section.title,
                       e.section.content_html if e.section.content_text.strip() else "", e.number)
            for e in entries if e.role not in ("abstract", "keywords", "references")
            and (thesis or e.section.content_text.strip())]
    warnings = []
    checks = await check_manuscript(db, project, entries, refs) if thesis or handoff else {}
    if thesis:
        if not abstract:
            warnings.append("No abstract section. Check whether your destination requires one.")
        if not any(e.role not in UNNUMBERED and e.section.content_text.strip() for e in entries):
            warnings.append("The thesis has no body text.")
        empty = [e.title for e in entries if e.role not in ("references", *MANUAL_LISTS)
                 and not e.section.content_text.strip()]
        if empty:
            warnings.append("Sections without their own text: " + ", ".join(empty))
        unresolved = [e.title for e in entries if any(marker in e.section.content_text.casefold()
                      for marker in ("[author input needed", "[citation needed", "[figure omitted"))]
        if unresolved:
            warnings.append("Resolve author, citation or missing figure placeholders in: " + ", ".join(unresolved))
        if not refs:
            warnings.append("No linked bibliography entries. Check citations and add sources in References.")
        if bibliography and bibliography.content_text.strip():
            warnings.append("Manual bibliography text precedes generated entries. Check for duplicates and omissions.")
        if any(s.key in MANUAL_LISTS for s in sections):
            warnings.append("Check manual text against generated lists. Empty lists are omitted. "
                            "Supplement lists remain manual.")
        review = checks["review"]
        if review and review["stale"]:
            warnings.append("The latest coverage review is stale. Review the saved manuscript again.")
        if review and review["status"] != "finished":
            warnings.append("The latest coverage review is incomplete. Check skipped or unfinished sections.")
        judgment = checks["judgment"]
        if judgment and judgment["stale"]:
            warnings.append("The recorded scientific review is stale. Reassess the current revision.")
        elif judgment and judgment["outcome"] == "revise":
            warnings.append("The recorded scientific review requests revision.")
        rules = [r for r in checks["rules"] if r["status"] not in ("unconfirmed", "unassessed")]
        if rules:
            warnings.append("Planning requirements not enforced by export: " +
                            "; ".join(f"{r['name']}: {r['value']}" for r in rules))
        if any(s.author_notes and "Unresolved citations:" in s.author_notes for s in sections):
            warnings.append("Imported citation markers may be plain text. Verify and link them in the editor.")
    visuals = await load_visuals(db, project_id, {v for s in body for v in PLACEMENT.findall(s.html)})
    doc = PaperDoc(
        title=project.title, authors=[AuthorInfo(a.name, a.affiliation, a.email) for a in authors],
        abstract_html=abstract.content_html if abstract and abstract.content_text.strip() else "",
        abstract_title=abstract.title if thesis and abstract else "Abstract",
        references_title=bibliography.title if thesis and bibliography else "References",
        references_html=bibliography.content_html if thesis and bibliography else "", keywords=project.keywords or [],
        sections=body, references=refs, template_key=tpl.key, citation_style=project.citation_style,
        thesis_profile=project.thesis_profile, warnings=warnings, visuals=visuals,
        ai_disclosure=await ai_disclosure_text(db, project_id) if include_disclosure else None,
    )
    return doc, checks


async def run_export(db: AsyncSession, export_id: uuid.UUID) -> None:
    exp = await db.get(DocumentExport, export_id)
    if exp is None or exp.status == "ready":
        return
    exp.status = "processing"
    await db.commit()
    try:
        doc = await build_paper_doc(db, exp.project_id)
        if exp.template:
            layout = get_template(exp.template)
            if (doc.template.key == "thesis") != (layout.key == "thesis"):
                raise ValueError("Export layout does not match the project type")
            doc.template_key, doc.template = layout.key, layout
        fn, ext, ctype = EXPORTERS[exp.format]
        data = fn(doc)
        safe = "".join(c if c.isalnum() else "_" for c in doc.title)[:60].strip("_") or "paper"
        key = f"exports/{exp.project_id}/{exp.id}.{ext}"
        await storage.put_bytes(key, data, ctype)
        exp.storage_key, exp.filename, exp.status = key, f"{safe}.{ext}", "ready"
        exp.warnings = doc.export_warnings(exp.format)
        await db.commit()
        TASKS.labels(task="export", status="success").inc()
    except Exception as e:
        await db.rollback()
        exp = await db.get(DocumentExport, export_id)
        exp.status, exp.error = "failed", str(e)[:1000]
        await db.commit()
        TASKS.labels(task="export", status="failed").inc()
        log.exception("export_failed", export_id=str(export_id))
