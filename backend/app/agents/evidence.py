"""Evidence packs, source labelling and citation-to-source mapping shared by agents."""

from __future__ import annotations

import re
import uuid
from dataclasses import dataclass, field

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Citation, EvidenceClaim, Reference, ResearchProject, ResearchSection, ResearchSource
from app.services.citations.formatting import make_cite_key
from app.services.embeddings import retrieve_passages
from app.services.export.html_blocks import cite_keys_in_order
from app.services.quality.metrics import sentences


@dataclass
class EvidenceItem:
    label: str
    source: ResearchSource
    passages: list[dict] = field(default_factory=list)

    def render(self) -> str:
        s = self.source
        authors = ", ".join(s.authors[:3]) + (" et al." if len(s.authors) > 3 else "")
        head = f"[{self.label}] {s.title} — {authors or 'Unknown authors'} ({s.year or 'n.d.'})"
        if s.venue:
            head += f", {s.venue}"
        body = []
        a = s.analysis or {}
        if a.get("findings"):
            body.append(f"Key findings (from abstract): {a['findings']}")
        for p in self.passages[:2]:
            loc = f" (p. {p['page']})" if p.get("page") else ""
            body.append(f"Passage{loc}: {p['text'][:900]}")
        if not self.passages and s.abstract:
            body.append(f"Abstract: {s.abstract[:1200]}")
        return head + "\n" + "\n".join(body)


@dataclass
class EvidencePack:
    items: list[EvidenceItem]

    def by_label(self) -> dict[str, EvidenceItem]:
        return {i.label: i for i in self.items}

    def render(self) -> str:
        if not self.items:
            return "(No literature evidence available. Do not cite any sources; mark needed citations as " \
                   "[CITATION NEEDED].)"
        return "\n\n".join(i.render() for i in self.items)


async def build_evidence_pack(db: AsyncSession, project: ResearchProject, query: str, max_sources: int = 10,
                              source_ids: set[uuid.UUID] | None = None) -> EvidencePack:
    passages = await retrieve_passages(db, project.id, query, k=16, source_ids=source_ids)
    order: list[uuid.UUID] = []
    grouped: dict[uuid.UUID, list[dict]] = {}
    for p in passages:
        if not p.get("source_id"):
            continue
        sid = uuid.UUID(p["source_id"])
        if sid not in grouped:
            order.append(sid)
            grouped[sid] = []
        if p["kind"] == "chunk":
            grouped[sid].append(p)
    stmt = select(ResearchSource).where(ResearchSource.project_id == project.id, ResearchSource.included.is_(True))
    if source_ids is not None:
        stmt = stmt.where(ResearchSource.id.in_(source_ids))
    sources = {s.id: s for s in await db.scalars(stmt)}
    # Fall back to most relevant/cited sources when embeddings are unavailable
    if len(order) < max_sources:
        for s in sorted(sources.values(), key=lambda s: (-(s.relevance_score or 0), -(s.citation_count or 0))):
            if s.id not in order:
                order.append(s.id)
            if len(order) >= max_sources:
                break
    items = []
    for sid in order[:max_sources]:
        if sid in sources:
            items.append(EvidenceItem(f"S{len(items) + 1}", sources[sid], grouped.get(sid, [])))
    return EvidencePack(items)


async def ensure_reference(db: AsyncSession, project_id: uuid.UUID, source: ResearchSource) -> Reference:
    ref = await db.scalar(select(Reference).where(Reference.project_id == project_id,
                                                  Reference.source_id == source.id))
    if ref:
        return ref
    if source.doi:
        ref = await db.scalar(select(Reference).where(Reference.project_id == project_id,
                                                      Reference.doi == source.doi))
        if ref:
            return ref
    existing = set((await db.scalars(select(Reference.cite_key).where(Reference.project_id == project_id))).all())
    extra = source.extra or {}
    ref = Reference(
        project_id=project_id, source_id=source.id,
        cite_key=make_cite_key(source.authors, source.year, source.title, existing),
        entry_type=extra.get("entry_type", "article"), title=source.title, authors=source.authors,
        year=source.year, venue=source.venue, volume=extra.get("volume"), issue=extra.get("issue"),
        pages=extra.get("pages"), publisher=extra.get("publisher"), doi=source.doi, url=source.url,
        verification_status="unverified",
    )
    db.add(ref)
    await db.flush()
    return ref


LABEL_RE = re.compile(r"\[(S\d+(?:\s*[,;]\s*S\d+)*)\]")


async def map_citations(db: AsyncSession, project_id: uuid.UUID, text: str, pack: EvidencePack
                        ) -> tuple[str, list[str], list[str]]:
    """Replace [S#] labels with [@citeKey] markers. Unknown labels are flagged, never silently kept.

    Returns (text, used_cite_keys, invalid_labels).
    """
    labels = pack.by_label()
    used: list[str] = []
    invalid: list[str] = []
    cache: dict[str, str] = {}

    async def key_for(label: str) -> str | None:
        if label in cache:
            return cache[label]
        item = labels.get(label)
        if not item:
            return None
        ref = await ensure_reference(db, project_id, item.source)
        cache[label] = ref.cite_key
        return ref.cite_key

    out, pos = [], 0
    for m in LABEL_RE.finditer(text):
        out.append(text[pos : m.start()])
        keys = []
        for lab in re.split(r"\s*[,;]\s*", m.group(1)):
            k = await key_for(lab.strip())
            if k:
                keys.append(k)
                if k not in used:
                    used.append(k)
            else:
                invalid.append(lab)
        out.append(f"[@{','.join(keys)}]" if keys else "[CITATION NEEDED]")
        pos = m.end()
    out.append(text[pos:])
    return "".join(out), used, invalid


async def sync_section_citations(db: AsyncSession, section: ResearchSection, pack: EvidencePack | None = None
                                 ) -> None:
    """Rebuild citation rows and evidence claims for a section from its current content."""
    keys = cite_keys_in_order(section.content_html)
    refs = {r.cite_key: r for r in (await db.scalars(
        select(Reference).where(Reference.project_id == section.project_id, Reference.cite_key.in_(keys or [""]))
    )).all()}
    await db.execute(delete(Citation).where(Citation.section_id == section.id))
    # Keep author-verified claims; regenerate the rest
    await db.execute(delete(EvidenceClaim).where(EvidenceClaim.section_id == section.id,
                                                 EvidenceClaim.status != "author_verified"))
    passages_by_source: dict[uuid.UUID, str] = {}
    if pack:
        for it in pack.items:
            txt = " … ".join(p["text"][:600] for p in it.passages[:2]) or (it.source.abstract or "")[:1200]
            passages_by_source[it.source.id] = txt
    missing = [r.source_id for r in refs.values() if r.source_id and r.source_id not in passages_by_source]
    if missing:
        for src in (await db.scalars(select(ResearchSource).where(ResearchSource.id.in_(missing)))).all():
            if src.abstract:
                passages_by_source[src.id] = src.abstract[:1200]
    for sent in sentences(section.content_text):
        sent_keys = re.findall(r"\[@([^\]]+)\]", sent)
        flat = [k.strip() for grp in sent_keys for k in grp.split(",") if k.strip()]
        for k in flat:
            ref = refs.get(k)
            if not ref:
                continue
            clean = re.sub(r"\s*\[@[^\]]+\]", "", sent).strip()
            claim = EvidenceClaim(
                project_id=section.project_id, section_id=section.id, claim_text=clean, reference_id=ref.id,
                source_id=ref.source_id, source_passage=passages_by_source.get(ref.source_id) if ref.source_id
                else None, locator=f"https://doi.org/{ref.doi}" if ref.doi else ref.url, status="needs_review",
            )
            db.add(claim)
            await db.flush()
            db.add(Citation(project_id=section.project_id, section_id=section.id, reference_id=ref.id,
                            claim_id=claim.id, context_text=clean[:500]))
    await db.flush()
