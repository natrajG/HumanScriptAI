import difflib
import json
import re
import uuid

from fastapi import APIRouter, Depends, File, HTTPException, Request, UploadFile
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sse_starlette.sse import EventSourceResponse

from app.agents import prompts
from app.agents.review import review_section
from app.agents.runtime import Deps
from app.agents.writing import citation_suggestions, finalize_write, prepare_write, technical_review
from app.core.config import settings
from app.core.db import get_db
from app.core.deps import ai_rate_limit, audit, current_user, load_project, load_section
from app.core.logging import get_logger
from app.models import AIGenerationLog, ResearchProject, ResearchSection, User
from app.schemas.api import AIDecisionIn, AILogOut, AIWriteIn, AnalyzeIn, RefineIn, ReviewOut
from app.services import editorial
from app.services.ai import AIContext, StreamSession, complete
from app.services.documents import InvalidDocument, extract_pages, validate_upload
from app.services.llm.base import LLMError, LLMRequest, Message
from app.services.quality.metrics import analyze_text, word_count
from app.services.quality.multi_model_validation import validate_with_multiple_models

router = APIRouter(tags=["ai"])
log = get_logger(__name__)


def _deps(request: Request, db: AsyncSession, project: ResearchProject, user: User) -> Deps:
    return Deps(db=db, project=project, user_id=user.id, session_factory=request.app.state.sessionmaker)


@router.post("/sections/{section_id}/ai/stream")
async def stream_write(section_id: uuid.UUID, body: AIWriteIn, request: Request,
                       user: User = Depends(ai_rate_limit), db: AsyncSession = Depends(get_db)):
    """Server-Sent Events: `status`, `sources`, `token`*, then `proposal` (or `error`).

    The section is NOT modified; the author accepts the proposal via PATCH /sections/{id}.
    """
    await load_section(db, section_id, user, "editor")
    sm = request.app.state.sessionmaker
    user_id = user.id

    async def events():
        async with sm() as s:
            sec = await s.get(ResearchSection, section_id)
            project = await s.get(ResearchProject, sec.project_id)
            d = Deps(db=s, project=project, user_id=user_id, session_factory=sm)
            try:
                yield {"event": "status", "data": json.dumps({"step": "retrieving_evidence"})}
                prepared = await prepare_write(d, sec, body.action, body.instructions, body.selection)
                yield {"event": "sources", "data": json.dumps(
                    [{"label": i.label, "title": i.source.title, "year": i.source.year, "doi": i.source.doi,
                      "url": i.source.url} for i in prepared.pack.items])}
                yield {"event": "status", "data": json.dumps({"step": "generating"})}
                ctx = d.ctx("academic_writer", prepared.request.task or f"section_{body.action}",
                            section_id=sec.id, contribution="suggested")
                stream = StreamSession(s, ctx, prepared.request)
                async for chunk in stream:
                    if await request.is_disconnected():
                        return
                    yield {"event": "token", "data": json.dumps(chunk)}
                yield {"event": "status", "data": json.dumps({"step": "mapping_citations"})}
                proposal = await finalize_write(d, sec, stream.text, prepared, stream.log)
                proposal["validation"] = await validate_with_multiple_models(d, sec, proposal["text"])
                proposal["action"] = body.action
                proposal["base_version"] = sec.version
                yield {"event": "proposal", "data": json.dumps(proposal)}
            except (ValueError, LLMError) as e:
                await s.rollback()
                yield {"event": "error", "data": json.dumps({"message": str(e)})}
            except Exception:  # noqa: BLE001
                await s.rollback()
                log.exception("stream_write_failed", section_id=str(section_id))
                yield {"event": "error", "data": json.dumps({"message": "Generation failed; see server logs."})}

    return EventSourceResponse(events(), ping=15, headers={"X-Accel-Buffering": "no"})


@router.post("/sections/{section_id}/ai/write")
async def write(section_id: uuid.UUID, body: AIWriteIn, request: Request, user: User = Depends(ai_rate_limit),
                db: AsyncSession = Depends(get_db)):
    """Non-streaming variant of /ai/stream returning the proposal."""
    sec, p = await load_section(db, section_id, user, "editor")
    d = _deps(request, db, p, user)
    try:
        prepared = await prepare_write(d, sec, body.action, body.instructions, body.selection)
        resp, entry = await complete(db, d.ctx("academic_writer", prepared.request.task, section_id=sec.id),
                                     prepared.request)
    except ValueError as e:
        raise HTTPException(400, str(e)) from None
    except LLMError as e:
        raise HTTPException(503, f"No language model available: {e}") from None
    proposal = await finalize_write(d, sec, resp.text, prepared, entry)
    proposal["validation"] = await validate_with_multiple_models(d, sec, proposal["text"])
    return {**proposal, "action": body.action, "base_version": sec.version}


@router.post("/sections/{section_id}/ai/technical-review")
async def section_technical_review(section_id: uuid.UUID, request: Request, user: User = Depends(ai_rate_limit),
                                   db: AsyncSession = Depends(get_db)):
    sec, p = await load_section(db, section_id, user, "reviewer")
    if not sec.content_text.strip():
        raise HTTPException(400, "Section is empty")
    try:
        out = await technical_review(_deps(request, db, p, user), sec)
    except LLMError as e:
        raise HTTPException(503, str(e)) from None
    await db.commit()
    return out


@router.post("/sections/{section_id}/ai/citation-suggestions")
async def section_citation_suggestions(section_id: uuid.UUID, request: Request,
                                       user: User = Depends(ai_rate_limit), db: AsyncSession = Depends(get_db)):
    sec, p = await load_section(db, section_id, user, "editor")
    if not sec.content_text.strip():
        raise HTTPException(400, "Section is empty")
    try:
        return await citation_suggestions(_deps(request, db, p, user), sec)
    except LLMError as e:
        raise HTTPException(503, str(e)) from None


@router.post("/sections/{section_id}/review", response_model=ReviewOut)
async def section_review(section_id: uuid.UUID, request: Request, user: User = Depends(ai_rate_limit),
                         db: AsyncSession = Depends(get_db)):
    sec, p = await load_section(db, section_id, user, "reviewer")
    if not sec.content_text.strip():
        raise HTTPException(400, "Section is empty")
    try:
        review = await review_section(_deps(request, db, p, user), sec)
    except LLMError as e:
        raise HTTPException(503, str(e)) from None
    await db.commit()
    return review


# ------------------------------------------------------------------ deterministic analysis & refiner
@router.post("/quality/analyze")
async def analyze(body: AnalyzeIn, user: User = Depends(current_user), db: AsyncSession = Depends(get_db)):
    """Deterministic writing-quality metrics (no LLM; explicit criteria)."""
    voice = None
    if body.project_id:
        voice = (await load_project(db, body.project_id, user)).voice_profile
    return analyze_text(body.text, voice).dict()


def word_diff(a: str, b: str) -> list[dict]:
    ta, tb = re.findall(r"\S+|\s+", a), re.findall(r"\S+|\s+", b)
    ops = []
    for tag, i1, i2, j1, j2 in difflib.SequenceMatcher(a=ta, b=tb, autojunk=False).get_opcodes():
        if tag == "equal":
            ops.append({"op": "equal", "text": "".join(ta[i1:i2])})
        else:
            if i2 > i1:
                ops.append({"op": "delete", "text": "".join(ta[i1:i2])})
            if j2 > j1:
                ops.append({"op": "insert", "text": "".join(tb[j1:j2])})
    return ops


@router.post("/ai/refine/extract-text")
async def extract_refine_text(file: UploadFile = File(...), _user: User = Depends(ai_rate_limit)):
    limit = min(settings.max_upload_mb, 40) * 1024 * 1024
    data = await file.read(limit + 1)
    if len(data) > limit:
        raise HTTPException(413, f"File exceeds {settings.max_upload_mb} MB")
    try:
        ctype = validate_upload(file.filename or "upload", file.content_type or "", data, settings.max_upload_mb)
        pages = extract_pages(data, ctype)
    except InvalidDocument as e:
        raise HTTPException(415, str(e)) from None
    text = "\n\n".join(p.text.strip() for p in pages if p.text.strip()).strip()
    if not text:
        raise HTTPException(400, "No extractable text found in file")
    max_chars = 20000
    truncated = len(text) > max_chars
    out = text[:max_chars]
    return {
        "filename": file.filename or "upload",
        "text": out,
        "word_count": word_count(out),
        "truncated": truncated,
    }


GOAL_TEXT = {
    "clarity": "make each sentence's point immediately clear",
    "concision": "remove redundant phrases and filler without losing content",
    "flow": "improve logical transitions between sentences and paragraphs",
    "sentence_variety": "vary sentence length, structure and openings where they are monotonous",
    "voice": "align the passage with the author's voice profile",
    "terminology": "use one consistent term for each concept and define acronyms on first use",
}


@router.post("/ai/refine")
async def refine(body: RefineIn, user: User = Depends(ai_rate_limit), db: AsyncSession = Depends(get_db)):
    """Academic Refiner: improves clarity/flow/voice while preserving claims, citations and numbers.

    Returns the revised text, a word-level diff, and before/after deterministic metrics so the author can
    judge every change. This is an editing aid, not a detector-evasion tool.
    """
    project = await load_project(db, body.project_id, user, "editor") if body.project_id else None
    voice = project.voice_profile if project else {}
    mode = "standard" if set(body.goals) & {"flow", "concision", "sentence_variety"} else "light"
    passage = editorial.prepare(body.text, mode)
    profile = editorial.select_profile("auto", body.text)
    brief = editorial.brief({"mode": mode, "analysis": profile}, body.text)
    user_msg = (f"{prompts.voice_instructions(voice)}\n\nGoals: " +
                "; ".join(GOAL_TEXT[g] for g in body.goals) +
                (f"\nAuthor instructions: {body.instructions}" if body.instructions else "") +
                f"\n\nPASSAGE:\n\"\"\"\n{passage.proposal}\n\"\"\"\n\nReturn only the revised passage.")
    req = LLMRequest(messages=[Message("system", prompts.REFINER + "\n" + brief), Message("user", user_msg)],
                     tier="standard",
                     temperature=0.35, max_tokens=min(4096, int(word_count(body.text) * 2.2) + 200),
                     task="academic_refine")
    ctx = AIContext(user_id=user.id, project_id=project.id if project else None, agent="academic_writer",
                    task="academic_refine", allow_paid=bool(project and project.allow_paid_models))
    try:
        resp, entry = await complete(db, ctx, req)
    except LLMError as e:
        raise HTTPException(503, str(e)) from None
    revised = re.sub(r'^(?:here(?:\'s| is)[^\n]*:\s*\n)|^"""|"""$', "", resp.text.strip(), flags=re.I).strip()
    issues = passage.issues(revised)
    terms = (voice or {}).get("preferred_terms") or []
    if any(isinstance(term, str) and term in body.text and term not in revised for term in terms):
        if "technical terms" not in issues:
            issues.append("technical terms")
    if not revised or len(revised.split()) < len(passage.proposal.split()) * 0.5:
        issues.append("missing content")
    if issues:
        revised = body.text
    await db.commit()
    before, after = analyze_text(body.text, voice), analyze_text(revised, voice)
    return {
        "revised": revised, "diff": word_diff(body.text, revised), "ai_log_id": str(entry.id),
        "before": {"scores": before.scores, "metrics": before.metrics},
        "after": {"scores": after.scores, "metrics": after.metrics},
        "warnings": ["Original retained: " + ", ".join(issues)] if issues else [],
        "retained": bool(issues), "profile": profile["profile"],
        "assessment": {"structure": passage.structure(), "evidence_issues": issues,
                       "integrity": editorial.integrity_checks(issues),
                       "overall_status": "failed" if issues else "unavailable",
                       "independent_review": False, "status": "retained" if issues else "local_only"},
        "model": f"{resp.provider}:{resp.model}",
    }


# ------------------------------------------------------------------ transparency log
@router.get("/projects/{project_id}/ai-logs", response_model=list[AILogOut])
async def ai_logs(project_id: uuid.UUID, limit: int = 200, user: User = Depends(current_user),
                  db: AsyncSession = Depends(get_db)):
    await load_project(db, project_id, user)
    return (await db.scalars(select(AIGenerationLog).where(AIGenerationLog.project_id == project_id)
                             .order_by(AIGenerationLog.created_at.desc()).limit(min(limit, 1000)))).all()


@router.post("/ai-logs/{log_id}/decision", response_model=AILogOut)
async def ai_decision(log_id: uuid.UUID, body: AIDecisionIn, request: Request, user: User = Depends(current_user),
                      db: AsyncSession = Depends(get_db)):
    entry = await db.get(AIGenerationLog, log_id)
    if entry is None or entry.project_id is None:
        raise HTTPException(404, "Log entry not found")
    await load_project(db, entry.project_id, user, "editor")
    entry.author_decision = body.decision
    await audit(db, request, user.id, f"ai.{body.decision}", "ai_log", str(entry.id))
    await db.commit()
    await db.refresh(entry)
    return entry
