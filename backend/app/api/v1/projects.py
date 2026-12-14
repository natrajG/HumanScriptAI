import re
import uuid
from datetime import UTC, datetime, timedelta

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.agents.evidence import sync_section_citations
from app.agents.outline import default_sections
from app.core.db import get_db
from app.core.deps import ROLE_RANK, audit, current_user, load_project, load_section, project_role
from app.models import (
    AIGenerationLog,
    ProjectAuthor,
    ProjectComment,
    ResearchProject,
    ResearchSection,
    ResearchSource,
    SectionVersion,
    User,
)
from app.schemas.api import (
    AuthorIn,
    AuthorOut,
    AuthorUpdate,
    CommentIn,
    CommentOut,
    CommentUpdate,
    ProjectCreate,
    ProjectOut,
    ProjectSummary,
    ProjectUpdate,
    ReorderIn,
    SectionCreate,
    SectionOut,
    SectionUpdate,
    VersionOut,
)
from app.services.export.html_blocks import html_to_text
from app.services.quality.metrics import word_count
from app.services.sanitize import sanitize_html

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
    for spec in default_sections(project.target_word_count):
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
    data = body.model_dump(exclude_unset=True)
    if "allow_paid_models" in data and p.owner_id != user.id:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Only the owner can change paid-model usage")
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
    from app.models import DocumentExport, SourceDocument
    from app.services import storage

    keys = [k for k in (await db.scalars(select(SourceDocument.storage_key).where(
        SourceDocument.project_id == p.id))).all()]
    keys += [k for k in (await db.scalars(select(DocumentExport.storage_key).where(
        DocumentExport.project_id == p.id, DocumentExport.storage_key.is_not(None)))).all()]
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
@router.get("/projects/{project_id}/sections", response_model=list[SectionOut])
async def list_sections(project_id: uuid.UUID, user: User = Depends(current_user), db: AsyncSession = Depends(get_db)):
    await load_project(db, project_id, user)
    return (await db.scalars(select(ResearchSection).where(ResearchSection.project_id == project_id)
                             .order_by(ResearchSection.position))).all()


def _slug(title: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", title.lower()).strip("_")[:50] or "section"


@router.post("/projects/{project_id}/sections", response_model=SectionOut, status_code=201)
async def create_section(project_id: uuid.UUID, body: SectionCreate, user: User = Depends(current_user),
                         db: AsyncSession = Depends(get_db)):
    p = await load_project(db, project_id, user, "editor")
    existing = (await db.scalars(select(ResearchSection).where(ResearchSection.project_id == p.id)
                                 .order_by(ResearchSection.position))).all()
    keys = {s.key for s in existing}
    key = base = body.key or _slug(body.title)
    i = 2
    while key in keys:
        key, i = f"{base}_{i}", i + 1
    pos = body.position if body.position is not None else len(existing)
    pos = max(0, min(pos, len(existing)))
    for s in existing:
        if s.position >= pos:
            s.position += 1
    sec = ResearchSection(project_id=p.id, key=key, title=body.title, position=pos, guidance=body.guidance,
                          word_target=body.word_target)
    db.add(sec)
    await db.commit()
    await db.refresh(sec)
    return sec


@router.post("/projects/{project_id}/sections/reorder", response_model=list[SectionOut])
async def reorder_sections(project_id: uuid.UUID, body: ReorderIn, user: User = Depends(current_user),
                           db: AsyncSession = Depends(get_db)):
    p = await load_project(db, project_id, user, "editor")
    sections = {s.id: s for s in (await db.scalars(select(ResearchSection).where(
        ResearchSection.project_id == p.id))).all()}
    if set(body.section_ids) != set(sections):
        raise HTTPException(400, "section_ids must contain every section of the project exactly once")
    for i, sid in enumerate(body.section_ids):
        sections[sid].position = i
    await db.commit()
    return (await db.scalars(select(ResearchSection).where(ResearchSection.project_id == p.id)
                             .order_by(ResearchSection.position))).all()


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
                log.contribution_type = "drafted" if body.change_source == "ai_generate" else "edited"
            snapshot = True
            if body.change_source == "autosave":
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


@router.delete("/sections/{section_id}", status_code=204)
async def delete_section(section_id: uuid.UUID, request: Request, user: User = Depends(current_user),
                         db: AsyncSession = Depends(get_db)):
    sec, p = await load_section(db, section_id, user, "editor")
    title = sec.title
    await db.execute(delete(ResearchSection).where(ResearchSection.id == sec.id))
    db.expunge(sec)
    await audit(db, request, user.id, "section.delete", "section", str(section_id), title=title)
    await db.flush()
    rest = (await db.scalars(select(ResearchSection).where(ResearchSection.project_id == p.id)
                             .order_by(ResearchSection.position))).all()
    for i, s in enumerate(rest):
        s.position = i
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
