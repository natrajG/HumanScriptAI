import asyncio
import re
import uuid
from datetime import UTC, datetime, timedelta
from typing import Literal
from urllib.parse import quote

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.agents import coverage
from app.agents.evidence import sync_section_citations
from app.agents.outline import default_sections
from app.agents.writing import GUIDED_TARGETS
from app.core.db import get_db
from app.core.deps import ROLE_RANK, audit, current_user, load_project, load_section, project_role
from app.models import (
    AgentRun,
    AIGenerationLog,
    ManuscriptAsset,
    ProjectAuthor,
    ProjectComment,
    ResearchProject,
    ResearchSection,
    ResearchSource,
    SectionVersion,
    SourceDocument,
    User,
    WritingReview,
)
from app.schemas.api import (
    AuthorIn,
    AuthorOut,
    AuthorUpdate,
    CommentIn,
    CommentOut,
    CommentUpdate,
    DraftImport,
    DraftPreview,
    OutlineApproval,
    OutlineItem,
    ProjectCreate,
    ProjectOut,
    ProjectSummary,
    ProjectUpdate,
    ReorderIn,
    SectionCreate,
    SectionOut,
    SectionUpdate,
    VersionOut,
    validate_project_layout,
)
from app.services import editorial, storage
from app.services.academic.synthesis import current_evidence
from app.services.assets import PLACEMENT, XREF, validate_placements
from app.services.documents import DOCX_TYPE, InvalidDocument
from app.services.draft_import import draft_content, preview_draft
from app.services.export.html_blocks import html_to_text
from app.services.outline_proposal import apply_proposal, snapshot
from app.services.quality.metrics import word_count
from app.services.sanitize import replace_review_text, sanitize_html
from app.services.section_tree import outline_entries

router = APIRouter(tags=["projects"])

AUTOSAVE_SNAPSHOT_INTERVAL = timedelta(minutes=5)


# ------------------------------------------------------------------ projects
async def _accessible_project_ids(db: AsyncSession, user: User):
    member = select(ProjectAuthor.project_id).where(ProjectAuthor.user_id == user.id)
    return select(ResearchProject).where(
        (ResearchProject.owner_id == user.id) | ResearchProject.id.in_(member))


@router.get("/projects", response_model=list[ProjectSummary])
async def list_projects(user: User = Depends(current_user), db: AsyncSession = Depends(get_db)):
    stmt = (await _accessible_project_ids(db, user)).order_by(ResearchProject.updated_at.desc())
    projects = (await db.scalars(stmt)).all()
    if not projects:
        return []
    ids = [p.id for p in projects]
    sec_rows = (await db.execute(
        select(ResearchSection.project_id, ResearchSection.content_text, ResearchSection.status)
        .where(ResearchSection.project_id.in_(ids)))).all()
    src_counts = dict((await db.execute(
        select(ResearchSource.project_id, func.count()).where(ResearchSource.project_id.in_(ids),
                                                              ResearchSource.included.is_(True))
        .group_by(ResearchSource.project_id))).all())
    roles = dict((await db.execute(select(ProjectAuthor.project_id, ProjectAuthor.role).where(
        ProjectAuthor.project_id.in_(ids), ProjectAuthor.user_id == user.id))).all())
    out = []
    for p in projects:
        rows = [r for r in sec_rows if r.project_id == p.id]
        out.append(ProjectSummary(
            id=p.id, title=p.title, domain=p.domain, venue=p.venue, status=p.status, template=p.template,
            updated_at=p.updated_at, word_count=sum(word_count(r.content_text) for r in rows),
            sections_drafted=sum(1 for r in rows if r.status in ("drafted", "approved")),
            sections_total=len(rows), sources=src_counts.get(p.id, 0),
            role="owner" if p.owner_id == user.id else roles.get(p.id, "viewer"),
        ))
    return out


@router.post("/projects", response_model=ProjectOut, status_code=201)
async def create_project(body: ProjectCreate, request: Request, user: User = Depends(current_user),
                         db: AsyncSession = Depends(get_db)):
    data = body.model_dump(exclude={"authors", "voice_profile"})
    project = ResearchProject(owner_id=user.id, **data,
                              voice_profile=body.voice_profile.model_dump() if body.voice_profile else {})
    db.add(project)
    await db.flush()
    authors = list(body.authors)
    if not any((a.email or "").lower() == user.email for a in authors):
        authors.insert(0, AuthorIn(name=user.full_name, email=user.email, affiliation=user.affiliation,
                                   orcid=user.orcid, role="owner", is_corresponding=not authors))
    for i, a in enumerate(authors):
        await _add_author(db, project, a, i, user)
    for spec in default_sections(project.target_word_count, project.paper_type):
        db.add(ResearchSection(project_id=project.id, **spec))
    await audit(db, request, user.id, "project.create", "project", str(project.id))
    await db.commit()
    await db.refresh(project)
    return project


async def _add_author(db: AsyncSession, project: ResearchProject, a: AuthorIn, position: int, actor: User
                      ) -> ProjectAuthor:
    linked = None
    if a.email:
        linked = await db.scalar(select(User).where(User.email == a.email.lower()))
    role = a.role
    if linked and linked.id == project.owner_id:
        role = "owner"
    elif role == "owner":
        role = "editor"  # only the creator is owner
    author = ProjectAuthor(project_id=project.id, user_id=linked.id if linked else None, name=a.name,
                           email=a.email.lower() if a.email else None, affiliation=a.affiliation, orcid=a.orcid,
                           role=role, position=position, is_corresponding=a.is_corresponding)
    db.add(author)
    await db.flush()
    return author


@router.get("/projects/{project_id}", response_model=ProjectOut)
async def get_project(project_id: uuid.UUID, user: User = Depends(current_user), db: AsyncSession = Depends(get_db)):
    return await load_project(db, project_id, user)


@router.get("/projects/{project_id}/role")
async def my_role(project_id: uuid.UUID, user: User = Depends(current_user), db: AsyncSession = Depends(get_db)):
    p = await load_project(db, project_id, user)
    return {"role": await project_role(db, p, user)}


@router.patch("/projects/{project_id}", response_model=ProjectOut)
async def update_project(project_id: uuid.UUID, body: ProjectUpdate, request: Request,
                         user: User = Depends(current_user), db: AsyncSession = Depends(get_db)):
    p = await load_project(db, project_id, user, "editor")
    data = body.model_dump(exclude_unset=True, exclude={"plan_base", "question_adoptions"})
    if body.plan_base or body.question_adoptions:
        await db.refresh(p, with_for_update=True)
        if body.plan_base != p.updated_at:
            raise HTTPException(409, "The plan or evidence changed. Reload before saving.")
    if body.question_adoptions:
        _, gaps, _ = await current_evidence(db, p)
        eligible = {g["id"] for g in gaps if g.get("id") and g["available"] and g.get("status") == "accepted"
                    and g.get("question")}
        if not body.question_adoptions.keys() <= eligible:
            raise HTTPException(409, "Only current, accepted gaps with supporting sources can supply questions.")
        questions = body.research_questions or []
        for question in body.question_adoptions.values():
            if not question.strip() or question != question.strip() or questions.count(question) != 1:
                raise HTTPException(422, "Include each adopted question exactly once in the plan.")
        p.research_gaps = [
            {**g, "adopted_question": body.question_adoptions[g["id"]]} if g.get("id") in body.question_adoptions else g
            for g in p.research_gaps
        ]
    for field in ("paper_type", "target_word_count", "template", "citation_style"):
        if field in data and data[field] is None:
            raise HTTPException(422, f"{field} cannot be null")
    if (data.get("paper_type", p.paper_type) == "thesis") != (p.paper_type == "thesis"):
        raise HTTPException(422, "Create a new project to switch between a thesis and a paper")
    try:
        validate_project_layout(p.paper_type, data.get("template", p.template),
                                data.get("target_word_count", p.target_word_count), body.thesis_profile)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    if body.thesis_profile is not None:
        data["thesis_profile"] = {**(p.thesis_profile or {}), **data["thesis_profile"]}
    if "allow_paid_models" in data and p.owner_id != user.id:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Only the owner can change paid-model usage")
    if p.paper_type == "thesis" and "target_word_count" in data and data["target_word_count"] != p.target_word_count:
        old = {s["key"]: s["word_target"] for s in default_sections(p.target_word_count, p.paper_type)}
        new = {s["key"]: s["word_target"] for s in default_sections(data["target_word_count"], p.paper_type)}
        sections = await db.scalars(select(ResearchSection).where(ResearchSection.project_id == p.id))
        for section in sections:
            if section.key in old and section.word_target == old[section.key]:
                section.word_target = new[section.key]
    if "voice_profile" in data:
        # Keep the learned profile from style references unless explicitly replaced
        learned = (p.voice_profile or {}).get("learned")
        data["voice_profile"] = {**data["voice_profile"], **({"learned": learned} if learned and
                                                             "learned" not in data["voice_profile"] else {})}
    for k, v in data.items():
        setattr(p, k, v)
    await audit(db, request, user.id, "project.update", "project", str(p.id), fields=list(data))
    await db.commit()
    await db.refresh(p)
    return p


@router.delete("/projects/{project_id}", status_code=204)
async def delete_project(project_id: uuid.UUID, request: Request, user: User = Depends(current_user),
                         db: AsyncSession = Depends(get_db)):
    p = await load_project(db, project_id, user, "owner")
    from app.models import DocumentExport
    from app.services import storage

    keys = [k for k in (await db.scalars(select(SourceDocument.storage_key).where(
        SourceDocument.project_id == p.id))).all()]
    keys += [k for k in (await db.scalars(select(DocumentExport.storage_key).where(
        DocumentExport.project_id == p.id, DocumentExport.storage_key.is_not(None)))).all()]
    keys += list(await db.scalars(select(ManuscriptAsset.storage_key).where(
        ManuscriptAsset.project_id == p.id, ManuscriptAsset.storage_key.is_not(None)).distinct()))
    await db.execute(delete(ResearchProject).where(ResearchProject.id == p.id))
    await audit(db, request, user.id, "project.delete", "project", str(project_id))
    await db.commit()
    for k in keys:  # private documents are removed with the project
        try:
            await storage.delete(k)
        except Exception:  # noqa: BLE001 - best effort; storage lifecycle rules catch leftovers
            pass


# ------------------------------------------------------------------ authors
@router.get("/projects/{project_id}/authors", response_model=list[AuthorOut])
async def list_authors(project_id: uuid.UUID, user: User = Depends(current_user), db: AsyncSession = Depends(get_db)):
    await load_project(db, project_id, user)
    return (await db.scalars(select(ProjectAuthor).where(ProjectAuthor.project_id == project_id)
                             .order_by(ProjectAuthor.position))).all()


@router.post("/projects/{project_id}/authors", response_model=AuthorOut, status_code=201)
async def add_author(project_id: uuid.UUID, body: AuthorIn, request: Request, user: User = Depends(current_user),
                     db: AsyncSession = Depends(get_db)):
    p = await load_project(db, project_id, user, "owner")
    if body.email and await db.scalar(select(ProjectAuthor.id).where(
            ProjectAuthor.project_id == p.id, ProjectAuthor.email == body.email.lower())):
        raise HTTPException(status.HTTP_409_CONFLICT, "Author already on this project")
    n = await db.scalar(select(func.count()).where(ProjectAuthor.project_id == p.id)) or 0
    a = await _add_author(db, p, body, n, user)
    await audit(db, request, user.id, "project.author_add", "project", str(p.id), author=a.name, role=a.role)
    await db.commit()
    return a


@router.patch("/projects/{project_id}/authors/{author_id}", response_model=AuthorOut)
async def update_author(project_id: uuid.UUID, author_id: uuid.UUID, body: AuthorUpdate, request: Request,
                        user: User = Depends(current_user), db: AsyncSession = Depends(get_db)):
    p = await load_project(db, project_id, user, "owner")
    a = await db.get(ProjectAuthor, author_id)
    if a is None or a.project_id != p.id:
        raise HTTPException(404, "Author not found")
    data = body.model_dump(exclude_unset=True)
    if "role" in data:
        if a.user_id == p.owner_id or data["role"] == "owner":
            raise HTTPException(400, "Ownership cannot be changed here")
    for k, v in data.items():
        setattr(a, k, v)
    await audit(db, request, user.id, "project.author_update", "project", str(p.id), fields=list(data))
    await db.commit()
    await db.refresh(a)
    return a


@router.delete("/projects/{project_id}/authors/{author_id}", status_code=204)
async def remove_author(project_id: uuid.UUID, author_id: uuid.UUID, request: Request,
                        user: User = Depends(current_user), db: AsyncSession = Depends(get_db)):
    p = await load_project(db, project_id, user, "owner")
    a = await db.get(ProjectAuthor, author_id)
    if a is None or a.project_id != p.id:
        raise HTTPException(404, "Author not found")
    if a.user_id == p.owner_id:
        raise HTTPException(400, "The owner cannot be removed")
    await db.execute(delete(ProjectAuthor).where(ProjectAuthor.id == a.id))
    await audit(db, request, user.id, "project.author_remove", "project", str(p.id), author=a.name)
    await db.commit()


# ------------------------------------------------------------------ sections
async def _locked_sections(db: AsyncSession, project_id: uuid.UUID) -> list[ResearchSection]:
    await db.scalar(select(ResearchProject.id).where(ResearchProject.id == project_id).with_for_update())
    return list(await db.scalars(select(ResearchSection).where(ResearchSection.project_id == project_id)
                                 .order_by(ResearchSection.position).execution_options(populate_existing=True)))


def _reindex(sections: list[ResearchSection], project: ResearchProject) -> None:
    try:
        entries = outline_entries(sections, project.paper_type == "thesis")
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    for position, entry in enumerate(entries):
        entry.section.position = position


async def _outline(db: AsyncSession, project: ResearchProject) -> list[OutlineItem]:
    sections = (await db.scalars(select(ResearchSection).where(ResearchSection.project_id == project.id)
                                 .order_by(ResearchSection.position))).all()
    return [OutlineItem(**SectionOut.model_validate(e.section).model_dump(), number=e.number, role=e.role)
            for e in outline_entries(sections, project.paper_type == "thesis")]


@router.post("/projects/{project_id}/outline/{run_id}/apply", status_code=204)
async def approve_outline(project_id: uuid.UUID, run_id: uuid.UUID, body: OutlineApproval, request: Request,
                          user: User = Depends(current_user), db: AsyncSession = Depends(get_db)):
    project = await load_project(db, project_id, user, "editor")
    await db.refresh(project, with_for_update=True)
    run = await db.scalar(select(AgentRun).where(
        AgentRun.id == run_id, AgentRun.project_id == project.id, AgentRun.workflow == "outline",
        AgentRun.status == "succeeded").with_for_update())
    if not run or project.paper_type != "thesis" or "proposal" not in run.result:
        raise HTTPException(404, "Thesis outline proposal not found")
    if run.result.get("applied_at"):
        raise HTTPException(409, "This proposal was already applied")
    proposal = run.result["proposal"]
    sections = list(await db.scalars(select(ResearchSection).where(ResearchSection.project_id == project.id)
                                     .order_by(ResearchSection.position).with_for_update()))
    if proposal["base"] != snapshot(project, sections):
        raise HTTPException(409, "The plan or outline changed. Generate a new proposal before applying.")
    if "evidence_ids" in proposal:
        _, _, sources = await current_evidence(db, project)
        if proposal["evidence_ids"] != sorted(str(s.id) for s in sources):
            raise HTTPException(409, "The evidence changed. Generate a new proposal before applying.")
    try:
        apply_proposal(project, sections, proposal, body)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    _reindex(sections, project)
    db.add_all(sections)
    run.result = {**run.result, "applied_at": datetime.now(UTC).isoformat(), "selection": body.model_dump()}
    await audit(db, request, user.id, "outline.apply", "run", str(run.id), project_id=str(project.id))
    await db.commit()


@router.get("/projects/{project_id}/sections", response_model=list[OutlineItem])
async def list_sections(project_id: uuid.UUID, user: User = Depends(current_user), db: AsyncSession = Depends(get_db)):
    p = await load_project(db, project_id, user)
    return await _outline(db, p)


def _slug(title: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", title.lower()).strip("_")[:50] or "section"


async def _draft(db: AsyncSession, project_id: uuid.UUID, document_id: uuid.UUID, *, lock: bool = False):
    stmt = select(SourceDocument).where(SourceDocument.id == document_id, SourceDocument.project_id == project_id,
                                        SourceDocument.purpose == "draft", SourceDocument.is_style_reference.is_(False))
    doc = await db.scalar(stmt.with_for_update() if lock else stmt)
    if not doc:
        raise HTTPException(404, "Draft not found in this project")
    return doc


def _check_importable(doc: SourceDocument) -> None:
    if doc.imported_at:
        raise HTTPException(409, "This draft was already imported")
    if doc.status != "ready":
        raise HTTPException(409, doc.error or "Wait for draft processing to finish")
    if doc.content_type not in (DOCX_TYPE, "text/plain", "text/markdown"):
        raise HTTPException(422, "Use DOCX, TXT, Markdown or pasted text for draft import")


@router.get("/projects/{project_id}/drafts/{document_id}/original")
async def download_draft(project_id: uuid.UUID, document_id: uuid.UUID, user: User = Depends(current_user),
                         db: AsyncSession = Depends(get_db)):
    await load_project(db, project_id, user, "editor")
    doc = await _draft(db, project_id, document_id)
    return Response(await storage.get_bytes(doc.storage_key), media_type=doc.content_type, headers={
        "Content-Disposition": f"attachment; filename*=UTF-8''{quote(doc.filename, safe='')}",
        "Cache-Control": "private, no-store", "X-Content-Type-Options": "nosniff"})


@router.get("/projects/{project_id}/drafts/{document_id}/preview", response_model=DraftPreview)
async def draft_preview(project_id: uuid.UUID, document_id: uuid.UUID, user: User = Depends(current_user),
                        db: AsyncSession = Depends(get_db)):
    p = await load_project(db, project_id, user, "editor")
    doc = await _draft(db, project_id, document_id)
    _check_importable(doc)
    try:
        data = await storage.get_bytes(doc.storage_key)
        return await asyncio.to_thread(preview_draft, data, doc.content_type, p.paper_type == "thesis")
    except InvalidDocument as exc:
        raise HTTPException(422, str(exc)) from exc


@router.post("/projects/{project_id}/drafts/{document_id}/import", status_code=201)
async def import_draft(project_id: uuid.UUID, document_id: uuid.UUID, body: DraftImport, request: Request,
                       user: User = Depends(current_user), db: AsyncSession = Depends(get_db)):
    p = await load_project(db, project_id, user, "editor")
    existing = await _locked_sections(db, p.id)
    doc = await _draft(db, p.id, document_id, lock=True)
    _check_importable(doc)
    parents: list[uuid.UUID] = []
    added = []
    for part in body.sections:
        if part.level > 1 and p.paper_type != "thesis":
            raise HTTPException(422, "Paper sections must be at level 1")
        html, notes = draft_content(part.text)
        if len(html) > 2_000_000:
            raise HTTPException(422, "Section too large for the editor. Split it before importing.")
        del parents[part.level - 1:]
        sid = uuid.uuid4()
        added.append(ResearchSection(
            id=sid, project_id=p.id, parent_id=parents[-1] if parents else None, key=f"draft_{sid.hex}",
            title=part.title, content_html=html, content_text=html_to_text(html), author_notes=notes,
            origin="author", version=1, status="drafted" if html else "empty", updated_by=user.id,
        ))
        parents.append(sid)
    index = next((i for i, s in enumerate(existing) if s.key == "references"), len(existing))
    _reindex(existing[:index] + added + existing[index:], p)
    db.add_all(added)
    await db.flush()
    for sec in added:
        db.add(SectionVersion(section_id=sec.id, version=1, content_html=sec.content_html,
                              content_text=sec.content_text, change_source="author", action="draft_import",
                              summary=f"Imported from {doc.filename} ({doc.id})", created_by=user.id))
    doc.imported_at = datetime.now(UTC)
    await audit(db, request, user.id, "draft.import", "document", str(doc.id), sections=len(added))
    await db.commit()
    return {"section_ids": [s.id for s in added]}


@router.post("/projects/{project_id}/sections", response_model=SectionOut, status_code=201)
async def create_section(project_id: uuid.UUID, body: SectionCreate, user: User = Depends(current_user),
                         db: AsyncSession = Depends(get_db)):
    p = await load_project(db, project_id, user, "editor")
    existing = await _locked_sections(db, p.id)
    keys = {s.key for s in existing}
    if p.paper_type == "thesis":
        keys.add("keywords")
    key = base = body.key or _slug(body.title)
    i = 2
    while key in keys:
        suffix = f"_{i}"
        key, i = base[:60 - len(suffix)] + suffix, i + 1
    pos = body.position if body.position is not None else len(existing)
    pos = max(0, min(pos, len(existing)))
    sec = ResearchSection(id=uuid.uuid4(), project_id=p.id, parent_id=body.parent_id,
                          key=key, title=body.title, position=pos, guidance=body.guidance,
                          word_target=body.word_target)
    existing.insert(pos, sec)
    _reindex(existing, p)
    db.add(sec)
    await db.commit()
    await db.refresh(sec)
    return sec


@router.post("/projects/{project_id}/sections/reorder", response_model=list[OutlineItem])
async def reorder_sections(project_id: uuid.UUID, body: ReorderIn, user: User = Depends(current_user),
                           db: AsyncSession = Depends(get_db)):
    p = await load_project(db, project_id, user, "editor")
    sections = {s.id: s for s in await _locked_sections(db, p.id)}
    if len(body.section_ids) != len(sections) or set(body.section_ids) != set(sections):
        raise HTTPException(400, "section_ids must contain every section of the project exactly once")
    for sid, parent in body.parents.items():
        if sid not in sections:
            raise HTTPException(422, "Unknown section in this project")
        sections[sid].parent_id = parent
    ordered = [sections[sid] for sid in body.section_ids]
    _reindex(ordered, p)
    await db.flush()
    result = await _outline(db, p)
    await db.commit()
    return result


@router.get("/sections/{section_id}", response_model=SectionOut)
async def get_section(section_id: uuid.UUID, user: User = Depends(current_user), db: AsyncSession = Depends(get_db)):
    sec, _ = await load_section(db, section_id, user)
    return sec


def _new_origin(current: str, change_source: str, was_empty: bool) -> str:
    if change_source == "ai_generate":
        return "ai_drafted"
    if change_source == "ai_edit":
        return "ai_edited" if current in ("ai_drafted", "ai_edited") or was_empty else "mixed"
    if was_empty:
        return "author"
    return current if current == "author" else "mixed"


@router.patch("/sections/{section_id}", response_model=SectionOut)
async def update_section(section_id: uuid.UUID, body: SectionUpdate, request: Request,
                         user: User = Depends(current_user), db: AsyncSession = Depends(get_db)):
    sec, p = await load_section(db, section_id, user, "editor")
    if body.content_html is not None and "data-asset" in body.content_html.lower():
        await db.scalar(select(ResearchProject.id).where(ResearchProject.id == p.id).with_for_update())
    if body.content_html is not None and body.base_version is not None:
        await db.refresh(sec, with_for_update=True)
    data = body.model_dump(exclude_unset=True, exclude={"content_html", "base_version", "change_source",
                                                         "ai_log_id", "summary"})
    for k, v in data.items():
        setattr(sec, k, v)
    if body.content_html is not None:
        if body.base_version is not None and body.base_version != sec.version:
            raise HTTPException(status.HTTP_409_CONFLICT,
                                detail={"message": "Section was modified by someone else", "version": sec.version})
        html = sanitize_html(body.content_html)
        if html != sec.content_html:
            try:
                await validate_placements(db, sec, html)
            except ValueError as exc:
                raise HTTPException(422, str(exc)) from exc
            assets_changed = any(pattern.findall(html) != pattern.findall(sec.content_html)
                                 for pattern in (PLACEMENT, XREF))
            was_empty = not sec.content_text.strip()
            log = None
            if body.ai_log_id:
                log = await db.get(AIGenerationLog, body.ai_log_id)
                if log is None or log.project_id != p.id:
                    raise HTTPException(400, "Unknown AI generation log for this project")
            sec.content_html = html
            sec.content_text = html_to_text(html)
            sec.origin = _new_origin(sec.origin, body.change_source, was_empty)
            sec.version += 1
            sec.updated_by = user.id
            if sec.status == "empty" and sec.content_text.strip():
                sec.status = "drafted"
            if log is not None:
                log.author_decision = "modified" if body.change_source == "author" else "accepted"
                drafted = body.change_source == "ai_generate" or log.task.removeprefix("section_") in GUIDED_TARGETS
                log.contribution_type = "drafted" if drafted else "edited"
            snapshot = True
            if body.change_source == "autosave" and not assets_changed:
                last = await db.scalar(select(SectionVersion).where(SectionVersion.section_id == sec.id)
                                       .order_by(SectionVersion.version.desc()).limit(1))
                snapshot = last is None or last.created_at < datetime.now(UTC) - AUTOSAVE_SNAPSHOT_INTERVAL
            if snapshot:
                db.add(SectionVersion(section_id=sec.id, version=sec.version, content_html=html,
                                      content_text=sec.content_text,
                                      change_source="author" if body.change_source == "autosave"
                                      else body.change_source,
                                      action="autosave" if body.change_source == "autosave" else None,
                                      summary=body.summary, created_by=user.id,
                                      ai_log_id=log.id if log else None))
            await sync_section_citations(db, sec)
            if body.change_source != "autosave":
                await audit(db, request, user.id, f"section.{body.change_source}", "section", str(sec.id),
                            version=sec.version)
    await db.commit()
    await db.refresh(sec)
    return sec


@router.post("/sections/{section_id}/reviews/{review_id}/findings/{index}/{decision}", response_model=SectionOut)
async def decide_finding(section_id: uuid.UUID, review_id: uuid.UUID, index: int,
                         decision: Literal["accept", "reject"], base_version: int, request: Request,
                         user: User = Depends(current_user), db: AsyncSession = Depends(get_db)):
    sec, project = await load_section(db, section_id, user, "editor")
    report = await db.get(WritingReview, review_id, with_for_update=True)
    if (not report or report.project_id != project.id or report.kind != "coverage"
            or not 0 <= index < len(report.issues)):
        raise HTTPException(404, "Review finding not found")
    issue = report.issues[index]
    anchors = issue["anchors"]
    if len(anchors) != 1 or anchors[0]["section_id"] != str(section_id) or not issue.get("replacement"):
        raise HTTPException(422, "This finding requires manual review")
    if issue.get("decision") or report.metrics["status"] != "finished":
        raise HTTPException(409, "Already decided or incomplete review")
    await db.refresh(sec, with_for_update=True)
    manifest, _ = await coverage.snapshot(db, project)
    anchor = anchors[0]
    if (sec.version != base_version or anchor["version"] != sec.version or manifest != report.metrics["manifest"]
            or coverage.questions_hash(project) != report.metrics["questions_hash"]):
        raise HTTPException(409, "The manuscript changed. Run a fresh review.")
    report.issues = [{**item, "decision": decision} if i == index else item for i, item in enumerate(report.issues)]
    await audit(db, request, user.id, f"review.{decision}", "review", str(report.id), finding=index)
    if decision == "reject":
        await db.commit()
        return sec
    text, before, after = sec.content_text, anchor["quote"], issue["replacement"]
    start = anchor["start"]
    if text.find(before) != start or text.rfind(before) != start:
        raise HTTPException(409, "Ambiguous passage. Run a fresh review.")
    try:
        html = replace_review_text(sec.content_html, before, after)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    expected = text[:start] + after + text[start + len(before):]
    if html_to_text(html) != expected or editorial.evidence_issues(before, after):
        raise HTTPException(422, "The change could affect protected content. Edit manually.")
    prior = await db.scalar(select(SectionVersion.id).where(SectionVersion.section_id == sec.id,
                                                           SectionVersion.version == sec.version))
    if prior is None:
        db.add(SectionVersion(section_id=sec.id, version=sec.version, content_html=sec.content_html,
                              content_text=text, change_source="author", summary="Before review correction",
                              created_by=sec.updated_by))
    update = SectionUpdate(content_html=html, base_version=base_version, change_source="ai_edit",
                           ai_log_id=uuid.UUID(issue["ai_log_id"]), summary=f"Review: {issue['category']}")
    return await update_section(section_id, update, request, user, db)


@router.delete("/sections/{section_id}", status_code=204)
async def delete_section(section_id: uuid.UUID, request: Request, user: User = Depends(current_user),
                         db: AsyncSession = Depends(get_db)):
    sec, p = await load_section(db, section_id, user, "editor")
    sections = await _locked_sections(db, p.id)
    if not any(s.id == section_id for s in sections):
        raise HTTPException(404, "Section not found")
    if any(s.parent_id == section_id for s in sections):
        raise HTTPException(409, "Move or delete the subsections first")
    title = sec.title
    await db.execute(delete(ResearchSection).where(ResearchSection.id == sec.id))
    db.expunge(sec)
    await audit(db, request, user.id, "section.delete", "section", str(section_id), title=title)
    await db.flush()
    _reindex([s for s in sections if s.id != section_id], p)
    await db.commit()


@router.get("/sections/{section_id}/versions", response_model=list[VersionOut])
async def list_versions(section_id: uuid.UUID, user: User = Depends(current_user), db: AsyncSession = Depends(get_db)):
    await load_section(db, section_id, user)
    rows = (await db.scalars(select(SectionVersion).where(SectionVersion.section_id == section_id)
                             .order_by(SectionVersion.version.desc()).limit(200))).all()
    return [VersionOut.model_validate(v).model_copy(update={"content_html": None}) for v in rows]


@router.get("/sections/{section_id}/versions/{version_id}", response_model=VersionOut)
async def get_version(section_id: uuid.UUID, version_id: uuid.UUID, user: User = Depends(current_user),
                      db: AsyncSession = Depends(get_db)):
    await load_section(db, section_id, user)
    v = await db.get(SectionVersion, version_id)
    if v is None or v.section_id != section_id:
        raise HTTPException(404, "Version not found")
    return v


@router.post("/sections/{section_id}/versions/{version_id}/restore", response_model=SectionOut)
async def restore_version(section_id: uuid.UUID, version_id: uuid.UUID, request: Request,
                          user: User = Depends(current_user), db: AsyncSession = Depends(get_db)):
    sec, _ = await load_section(db, section_id, user, "editor")
    v = await db.get(SectionVersion, version_id)
    if v is None or v.section_id != sec.id:
        raise HTTPException(404, "Version not found")
    if "data-asset" in v.content_html:
        await db.scalar(select(ResearchProject.id).where(ResearchProject.id == sec.project_id).with_for_update())
    try:
        await validate_placements(db, sec, v.content_html)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    sec.content_html, sec.content_text = v.content_html, v.content_text
    sec.version += 1
    sec.updated_by = user.id
    db.add(SectionVersion(section_id=sec.id, version=sec.version, content_html=v.content_html,
                          content_text=v.content_text, change_source="restore",
                          summary=f"Restored version {v.version}", created_by=user.id))
    await sync_section_citations(db, sec)
    await audit(db, request, user.id, "section.restore", "section", str(sec.id), from_version=v.version)
    await db.commit()
    await db.refresh(sec)
    return sec


# ------------------------------------------------------------------ comments
async def _comment_out(db: AsyncSession, comments: list[ProjectComment]) -> list[CommentOut]:
    ids = {c.author_id for c in comments if c.author_id}
    names = dict((await db.execute(select(User.id, User.full_name).where(User.id.in_(ids)))).all()) if ids else {}
    return [CommentOut.model_validate(c).model_copy(update={"author_name": names.get(c.author_id)})
            for c in comments]


@router.get("/projects/{project_id}/comments", response_model=list[CommentOut])
async def list_comments(project_id: uuid.UUID, section_id: uuid.UUID | None = None,
                        user: User = Depends(current_user), db: AsyncSession = Depends(get_db)):
    await load_project(db, project_id, user)
    stmt = select(ProjectComment).where(ProjectComment.project_id == project_id)
    if section_id:
        stmt = stmt.where(ProjectComment.section_id == section_id)
    return await _comment_out(db, list((await db.scalars(stmt.order_by(ProjectComment.created_at))).all()))


@router.post("/projects/{project_id}/comments", response_model=CommentOut, status_code=201)
async def add_comment(project_id: uuid.UUID, body: CommentIn, user: User = Depends(current_user),
                      db: AsyncSession = Depends(get_db)):
    p = await load_project(db, project_id, user, "reviewer")
    if body.section_id:
        sec = await db.get(ResearchSection, body.section_id)
        if sec is None or sec.project_id != p.id:
            raise HTTPException(400, "Section not in project")
    c = ProjectComment(project_id=p.id, author_id=user.id, **body.model_dump())
    db.add(c)
    await db.commit()
    await db.refresh(c)
    return (await _comment_out(db, [c]))[0]


@router.patch("/comments/{comment_id}", response_model=CommentOut)
async def update_comment(comment_id: uuid.UUID, body: CommentUpdate, user: User = Depends(current_user),
                         db: AsyncSession = Depends(get_db)):
    c = await db.get(ProjectComment, comment_id)
    if c is None:
        raise HTTPException(404, "Comment not found")
    p = await load_project(db, c.project_id, user, "reviewer")
    if body.body is not None:
        if c.author_id != user.id:
            raise HTTPException(403, "Only the comment author can edit it")
        c.body = body.body
    if body.resolved is not None:
        c.resolved = body.resolved
    await db.commit()
    await db.refresh(c)
    _ = p
    return (await _comment_out(db, [c]))[0]


@router.delete("/comments/{comment_id}", status_code=204)
async def delete_comment(comment_id: uuid.UUID, user: User = Depends(current_user), db: AsyncSession = Depends(get_db)):
    c = await db.get(ProjectComment, comment_id)
    if c is None:
        raise HTTPException(404, "Comment not found")
    p = await load_project(db, c.project_id, user)
    role = await project_role(db, p, user)
    if c.author_id != user.id and ROLE_RANK.get(role or "viewer", 0) < ROLE_RANK["owner"]:
        raise HTTPException(403, "Not allowed")
    await db.execute(delete(ProjectComment).where(ProjectComment.id == c.id))
    await db.commit()
