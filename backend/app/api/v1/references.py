import uuid
from datetime import UTC, datetime

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import Response
from sqlalchemy import delete, func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.agents.evidence import ensure_reference
from app.core.db import get_db
from app.core.deps import audit, current_user, load_project
from app.models import Citation, EvidenceClaim, Reference, ResearchSection, ResearchSource, User
from app.schemas.api import DoiIn, EvidenceOut, EvidenceUpdate, ReferenceIn, ReferenceOut, ReferenceUpdate
from app.services.academic.search import fetch_by_doi, normalize_doi
from app.services.citations.formatting import STYLES, dedupe_key, format_reference, make_cite_key, to_bibtex
from app.services.jobs import verify_one

router = APIRouter(tags=["references"])


async def _cite_counts(db: AsyncSession, project_id: uuid.UUID) -> dict[uuid.UUID, int]:
    return dict((await db.execute(select(Citation.reference_id, func.count()).where(
        Citation.project_id == project_id).group_by(Citation.reference_id))).all())


def _out(ref: Reference, style: str, counts: dict, number: int | None = None) -> ReferenceOut:
    return ReferenceOut.model_validate(ref).model_copy(update={
        "formatted": format_reference(ref, style, number), "cited_count": counts.get(ref.id, 0)})


async def _get_ref(db: AsyncSession, ref_id: uuid.UUID, user: User, role: str = "viewer"):
    ref = await db.get(Reference, ref_id)
    if ref is None:
        raise HTTPException(404, "Reference not found")
    p = await load_project(db, ref.project_id, user, role)
    return ref, p


@router.get("/projects/{project_id}/references", response_model=list[ReferenceOut])
async def list_references(project_id: uuid.UUID, style: str | None = None, user: User = Depends(current_user),
                          db: AsyncSession = Depends(get_db)):
    p = await load_project(db, project_id, user)
    refs = (await db.scalars(select(Reference).where(Reference.project_id == p.id)
                             .order_by(Reference.created_at))).all()
    counts = await _cite_counts(db, p.id)
    return [_out(r, style or p.citation_style, counts, i + 1) for i, r in enumerate(refs)]


@router.post("/projects/{project_id}/references", response_model=ReferenceOut, status_code=201)
async def create_reference(project_id: uuid.UUID, body: ReferenceIn, user: User = Depends(current_user),
                           db: AsyncSession = Depends(get_db)):
    """Manual references start 'unverified' and are verified against Crossref/OpenAlex on demand."""
    p = await load_project(db, project_id, user, "editor")
    doi = normalize_doi(body.doi)
    if doi and (dup := await db.scalar(select(Reference).where(Reference.project_id == p.id, Reference.doi == doi))):
        raise HTTPException(409, detail={"message": "Reference with this DOI exists", "id": str(dup.id)})
    keys = set((await db.scalars(select(Reference.cite_key).where(Reference.project_id == p.id))).all())
    ref = Reference(project_id=p.id, **{**body.model_dump(), "doi": doi},
                    cite_key=make_cite_key(body.authors, body.year, body.title, keys))
    db.add(ref)
    await db.commit()
    await db.refresh(ref)
    return _out(ref, p.citation_style, {})


@router.post("/projects/{project_id}/references/from-doi", response_model=ReferenceOut, status_code=201)
async def reference_from_doi(project_id: uuid.UUID, body: DoiIn, user: User = Depends(current_user),
                             db: AsyncSession = Depends(get_db)):
    """Create a reference from authoritative DOI metadata (Crossref/OpenAlex). Unknown DOIs are rejected."""
    p = await load_project(db, project_id, user, "editor")
    doi = normalize_doi(body.doi)
    if not doi:
        raise HTTPException(400, "Invalid DOI")
    existing = await db.scalar(select(Reference).where(Reference.project_id == p.id, Reference.doi == doi))
    if existing:
        return _out(existing, p.citation_style, await _cite_counts(db, p.id))
    rec = await fetch_by_doi(doi)
    if rec is None:
        raise HTTPException(404, "DOI could not be resolved in Crossref or OpenAlex")
    src = await db.scalar(select(ResearchSource).where(ResearchSource.project_id == p.id, ResearchSource.doi == doi))
    if src is None:
        src = ResearchSource(project_id=p.id, provider=rec.provider, doi=rec.doi, title=rec.title,
                             authors=rec.authors, year=rec.year, venue=rec.venue, abstract=rec.abstract, url=rec.url,
                             citation_count=rec.citation_count, included=True,
                             extra={k: getattr(rec, k) for k in ("volume", "issue", "pages", "publisher",
                                                                 "entry_type") if getattr(rec, k)})
        db.add(src)
        await db.flush()
    ref = await ensure_reference(db, p.id, src)
    ref.verification_status, ref.verified_at = "verified", datetime.now(UTC)
    ref.verification_details = {"method": "doi_import", "authoritative": {"title": rec.title, "doi": rec.doi}}
    await db.commit()
    await db.refresh(ref)
    return _out(ref, p.citation_style, {})


@router.post("/sources/{source_id}/reference", response_model=ReferenceOut, status_code=201)
async def reference_from_source(source_id: uuid.UUID, user: User = Depends(current_user),
                                db: AsyncSession = Depends(get_db)):
    src = await db.get(ResearchSource, source_id)
    if src is None:
        raise HTTPException(404, "Source not found")
    p = await load_project(db, src.project_id, user, "editor")
    ref = await ensure_reference(db, p.id, src)
    await db.commit()
    await db.refresh(ref)
    return _out(ref, p.citation_style, await _cite_counts(db, p.id))


@router.get("/references/{ref_id}/formats")
async def reference_formats(ref_id: uuid.UUID, user: User = Depends(current_user),
                            db: AsyncSession = Depends(get_db)) -> dict[str, str]:
    ref, _ = await _get_ref(db, ref_id, user)
    return {**{style: format_reference(ref, style) for style in STYLES}, "bibtex": to_bibtex(ref)}


@router.patch("/references/{ref_id}", response_model=ReferenceOut)
async def update_reference(ref_id: uuid.UUID, body: ReferenceUpdate, user: User = Depends(current_user),
                           db: AsyncSession = Depends(get_db)):
    ref, p = await _get_ref(db, ref_id, user, "editor")
    data = body.model_dump(exclude_unset=True)
    if "doi" in data:
        data["doi"] = normalize_doi(data["doi"])
    for k, v in data.items():
        setattr(ref, k, v)
    if data:  # bibliographic data changed: must be re-verified
        ref.verification_status, ref.verified_at = "unverified", None
    await db.commit()
    await db.refresh(ref)
    return _out(ref, p.citation_style, await _cite_counts(db, p.id))


@router.delete("/references/{ref_id}", status_code=204)
async def delete_reference(ref_id: uuid.UUID, force: bool = False, user: User = Depends(current_user),
                           db: AsyncSession = Depends(get_db)):
    ref, p = await _get_ref(db, ref_id, user, "editor")
    used = (await _cite_counts(db, p.id)).get(ref.id, 0)
    if used and not force:
        raise HTTPException(409, f"Reference is cited {used} time(s); remove citations first or use force=true")
    await db.execute(delete(Reference).where(Reference.id == ref.id))
    await db.commit()


@router.post("/references/{ref_id}/verify", response_model=ReferenceOut)
async def verify_reference_endpoint(ref_id: uuid.UUID, request: Request, user: User = Depends(current_user),
                                    db: AsyncSession = Depends(get_db)):
    ref, p = await _get_ref(db, ref_id, user, "editor")
    status = await verify_one(ref)
    await audit(db, request, user.id, "reference.verify", "reference", str(ref.id), result=status)
    await db.commit()
    await db.refresh(ref)
    return _out(ref, p.citation_style, await _cite_counts(db, p.id))


@router.post("/projects/{project_id}/references/dedupe")
async def dedupe_references(project_id: uuid.UUID, user: User = Depends(current_user),
                            db: AsyncSession = Depends(get_db)):
    """Merge duplicate references (same DOI or normalized title); citations are re-pointed to the survivor."""
    p = await load_project(db, project_id, user, "editor")
    refs = (await db.scalars(select(Reference).where(Reference.project_id == p.id)
                             .order_by(Reference.created_at))).all()
    groups: dict[str, list[Reference]] = {}
    for r in refs:
        groups.setdefault(dedupe_key(r.title, r.doi), []).append(r)
    merged = []
    rank = {"verified": 0, "mismatch": 1, "unverified": 2, "not_found": 3, "suspicious": 4}
    for dupes in groups.values():
        if len(dupes) < 2:
            continue
        keep = sorted(dupes, key=lambda r: (rank.get(r.verification_status, 5), r.created_at))[0]
        for r in dupes:
            if r.id == keep.id:
                continue
            await db.execute(update(Citation).where(Citation.reference_id == r.id).values(reference_id=keep.id))
            await db.execute(update(EvidenceClaim).where(EvidenceClaim.reference_id == r.id)
                             .values(reference_id=keep.id))
            # Rewrite cite keys inside section HTML
            for sec in (await db.scalars(select(ResearchSection).where(
                    ResearchSection.project_id == p.id, ResearchSection.content_html.contains(r.cite_key)))).all():
                sec.content_html = sec.content_html \
                    .replace(f'data-cite="{r.cite_key}"', f'data-cite="{keep.cite_key}"') \
                    .replace(f",{r.cite_key}", f",{keep.cite_key}").replace(f"{r.cite_key},", f"{keep.cite_key},") \
                    .replace(f"[{r.cite_key}]", f"[{keep.cite_key}]")
                sec.content_text = sec.content_text.replace(f"@{r.cite_key}", f"@{keep.cite_key}")
            merged.append({"removed": r.cite_key, "kept": keep.cite_key})
            await db.execute(delete(Reference).where(Reference.id == r.id))
    await db.commit()
    return {"merged": merged}


@router.get("/projects/{project_id}/references.bib")
async def bibtex(project_id: uuid.UUID, user: User = Depends(current_user), db: AsyncSession = Depends(get_db)):
    p = await load_project(db, project_id, user)
    refs = (await db.scalars(select(Reference).where(Reference.project_id == p.id)
                             .order_by(Reference.cite_key))).all()
    body = "\n\n".join(to_bibtex(r) for r in refs) + "\n"
    return Response(body, media_type="application/x-bibtex",
                    headers={"Content-Disposition": 'attachment; filename="references.bib"'})


# ------------------------------------------------------------------ evidence map
@router.get("/projects/{project_id}/evidence", response_model=list[EvidenceOut])
async def list_evidence(project_id: uuid.UUID, section_id: uuid.UUID | None = None, status: str | None = None,
                        claim_id: uuid.UUID | None = None,
                        user: User = Depends(current_user), db: AsyncSession = Depends(get_db)):
    await load_project(db, project_id, user)
    stmt = select(EvidenceClaim).where(EvidenceClaim.project_id == project_id)
    if claim_id:
        stmt = stmt.where(EvidenceClaim.id == claim_id)
    if section_id:
        stmt = stmt.where(EvidenceClaim.section_id == section_id)
    if status:
        stmt = stmt.where(EvidenceClaim.status == status)
    return (await db.scalars(stmt.order_by(EvidenceClaim.created_at).limit(2000))).all()


@router.patch("/evidence/{claim_id}", response_model=EvidenceOut)
async def update_evidence(claim_id: uuid.UUID, body: EvidenceUpdate, request: Request,
                          user: User = Depends(current_user), db: AsyncSession = Depends(get_db)):
    claim = await db.get(EvidenceClaim, claim_id)
    if claim is None:
        raise HTTPException(404, "Claim not found")
    await load_project(db, claim.project_id, user, "reviewer")
    for k, v in body.model_dump(exclude_unset=True).items():
        setattr(claim, k, v)
    await audit(db, request, user.id, "evidence.update", "evidence_claim", str(claim.id), status=claim.status)
    await db.commit()
    await db.refresh(claim)
    return claim
