from datetime import UTC, datetime
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel, ConfigDict, Field, model_validator
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.agents.runtime import Deps
from app.agents.source_chat import TASKS, answer
from app.core.db import get_db
from app.core.deps import ai_rate_limit, current_user, load_project
from app.models import ResearchSection, ResearchSource, SourceDocument, SourceMessage, SourceSet, User
from app.services import storage
from app.services.llm.base import LLMError

router = APIRouter(prefix="/projects/{project_id}/notebook")


class Selection(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    name: str = Field(min_length=1, max_length=150, pattern=r"^[^\x00]+$")
    kind: Literal["collection", "thread"]
    source_ids: list[UUID] = Field(min_length=1, max_length=10)


class Question(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    question: str = Field("", max_length=1500, pattern=r"^[^\x00]*$")
    mode: Literal["ask", "summary", "compare", "theory", "argument", "gaps", "introduction"] = "ask"
    note_ids: list[UUID] = Field(default_factory=list, max_length=3)

    @model_validator(mode="after")
    def check_input(self):
        if self.mode == "ask" and not self.question:
            raise ValueError("Enter a question")
        if bool(self.note_ids) != (self.mode == "introduction"):
            raise ValueError("Select notes only for an introduction, and at least one for that mode")
        return self


class Brief(BaseModel):
    section_id: UUID
    note_ids: list[UUID] = Field(min_length=1, max_length=10)


async def check_sources(db: AsyncSession, project_id: UUID, ids: set[UUID]):
    found = set(await db.scalars(select(ResearchSource.id).where(
        ResearchSource.project_id == project_id, ResearchSource.id.in_(ids), ResearchSource.included.is_(True))))
    if not ids or found != ids:
        raise HTTPException(422, "Select only available, included sources from this project.")


async def get_thread(db: AsyncSession, project_id: UUID, thread_id: UUID, lock: bool = False):
    stmt = select(SourceSet).where(SourceSet.project_id == project_id, SourceSet.kind == "thread",
                                   SourceSet.id == thread_id)
    thread = await db.scalar(stmt.with_for_update() if lock else stmt)
    if not thread:
        raise HTTPException(404, "Conversation not found")
    return thread


def saved_notes(project_id: UUID):
    return select(SourceMessage).join(SourceSet).where(
        SourceSet.project_id == project_id, SourceMessage.saved_at.is_not(None))


async def selected_notes(db: AsyncSession, project_id: UUID, ids: list[UUID], scope: set[UUID] | None = None):
    notes = {m.id: m for m in await db.scalars(saved_notes(project_id).where(SourceMessage.id.in_(ids)))}
    if len(notes) != len(ids):
        raise HTTPException(422, "Choose distinct saved notes from this project")
    evidence = [c["evidence"] for m in notes.values() for c in m.claims]
    sources = {UUID(e["source_id"]) for e in evidence}
    if scope is not None and not sources <= scope:
        raise HTTPException(422, "The selected notes cite sources outside this conversation")
    await check_sources(db, project_id, sources)
    docs = {UUID(e["document_id"]) for e in evidence if e["document_id"]}
    if docs:
        available = set(await db.scalars(select(SourceDocument.id).where(
            SourceDocument.project_id == project_id, SourceDocument.id.in_(docs),
            SourceDocument.purpose == "evidence", SourceDocument.status == "ready",
            SourceDocument.source_id.in_(sources))))
        if docs != available:
            raise HTTPException(409, "A note's original document is no longer available")
    return [notes[i] for i in ids]


@router.get("")
async def notebook(project_id: UUID, db: AsyncSession = Depends(get_db), user: User = Depends(current_user)):
    await load_project(db, project_id, user)
    sets = await db.scalars(select(SourceSet).where(SourceSet.project_id == project_id)
                            .order_by(SourceSet.created_at.desc()))
    notes = await db.scalars(saved_notes(project_id).order_by(SourceMessage.saved_at.desc()))
    return {"sets": sets.all(), "notes": notes.all()}


@router.post("/sets", status_code=201)
async def create_set(project_id: UUID, body: Selection, db: AsyncSession = Depends(get_db),
                     user: User = Depends(current_user)):
    await load_project(db, project_id, user, "editor")
    ids = set(body.source_ids)
    if len(ids) != len(body.source_ids):
        raise HTTPException(422, "Select each source once")
    await check_sources(db, project_id, ids)
    selection = SourceSet(project_id=project_id, **body.model_dump(mode="json"))
    db.add(selection)
    await db.commit()
    return selection


@router.get("/threads/{thread_id}")
async def messages(project_id: UUID, thread_id: UUID, db: AsyncSession = Depends(get_db),
                   user: User = Depends(current_user)):
    await load_project(db, project_id, user)
    await get_thread(db, project_id, thread_id)
    return (await db.scalars(select(SourceMessage).where(SourceMessage.thread_id == thread_id)
                             .order_by(SourceMessage.created_at, SourceMessage.id))).all()


@router.post("/threads/{thread_id}", status_code=201)
async def ask(project_id: UUID, thread_id: UUID, body: Question, db: AsyncSession = Depends(get_db),
              user: User = Depends(ai_rate_limit)):
    project = await load_project(db, project_id, user, "editor")
    thread = await get_thread(db, project_id, thread_id, lock=True)
    ids = {UUID(s) for s in thread.source_ids}
    await check_sources(db, project_id, ids)
    if body.mode == "compare" and len(ids) < 2:
        raise HTTPException(422, "Select at least two studies to compare")
    notes = await selected_notes(db, project_id, body.note_ids, ids) if body.note_ids else []
    history = (await db.scalars(select(SourceMessage).where(SourceMessage.thread_id == thread_id)
                                .order_by(SourceMessage.created_at.desc()).limit(3))).all()
    try:
        claims = await answer(Deps(db, project, user.id), ids, body.mode, body.question, list(reversed(history)), notes)
    except LLMError as exc:
        raise HTTPException(503, "Cannot generate a source answer right now. Retry later.") from exc
    await check_sources(db, project_id, ids)
    message = SourceMessage(thread_id=thread.id, question=body.question or TASKS[body.mode], mode=body.mode,
                            claims=claims, note_ids=[str(i) for i in body.note_ids])
    db.add(message)
    await db.commit()
    return message


@router.post("/notes/{message_id}")
async def save_note(project_id: UUID, message_id: UUID, db: AsyncSession = Depends(get_db),
                    user: User = Depends(current_user)):
    await load_project(db, project_id, user, "editor")
    message = await db.scalar(select(SourceMessage).join(SourceSet).where(
        SourceSet.project_id == project_id, SourceMessage.id == message_id))
    if not message:
        raise HTTPException(404, "Answer not found")
    if not message.claims:
        raise HTTPException(422, "Insufficient evidence to save this answer")
    if not message.saved_at:
        message.saved_at = datetime.now(UTC)
        await db.commit()
        await db.refresh(message)
    return message


@router.post("/brief", status_code=204)
async def append_brief(project_id: UUID, body: Brief, db: AsyncSession = Depends(get_db),
                       user: User = Depends(current_user)):
    await load_project(db, project_id, user, "editor")
    notes = await selected_notes(db, project_id, body.note_ids)
    section = await db.scalar(select(ResearchSection).where(
        ResearchSection.id == body.section_id, ResearchSection.project_id == project_id).with_for_update())
    if not section:
        raise HTTPException(404, "Section not found")
    text = section.author_notes or ""
    for note in notes:
        marker = f"[Research note {note.id}]"
        if marker in text:
            continue
        lines = [f"{marker} AI summary for verification: {note.question}"]
        for claim in note.claims:
            e = claim["evidence"]
            locator = f"passage {e['index'] + 1}" if e["index"] is not None else "abstract"
            if e["page"] is not None:
                locator = f"p. {e['page']}, {locator}"
            lines.append(f"{claim['text']} ({e['title']}, {locator}; source {e['source_id']})")
        text += ("\n\n" if text else "") + "\n".join(lines)
    if len(text) > 20_000:
        raise HTTPException(422, "These notes exceed the section brief limit. Choose fewer notes.")
    section.author_notes = text
    section.updated_by = user.id
    await db.commit()


@router.get("/pdf/{document_id}")
async def read_pdf(project_id: UUID, document_id: UUID, db: AsyncSession = Depends(get_db),
                   user: User = Depends(current_user)):
    await load_project(db, project_id, user)
    doc = await db.scalar(select(SourceDocument).where(
        SourceDocument.id == document_id, SourceDocument.project_id == project_id,
        SourceDocument.purpose == "evidence", SourceDocument.status == "ready",
        SourceDocument.source_id.is_not(None), SourceDocument.content_type == "application/pdf"))
    if not doc:
        raise HTTPException(404, "Evidence PDF not found")
    return Response(await storage.get_bytes(doc.storage_key), media_type="application/pdf", headers={
        "Cache-Control": "private, no-store", "X-Content-Type-Options": "nosniff"})
