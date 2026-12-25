"""Keep generated claims tied to the reviewed sources and separate from author decisions."""

import re
from uuid import UUID, uuid4

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import defer

from app.models import ResearchProject, ResearchSource

CLAIMS = {
    "background": ("statement",),
    "themes": ("name", "summary"),
    "common_approaches": ("approach",),
    "disagreements": ("comparison",),
    "limitations": ("limitation",),
    "gaps": ("hypothesis", "category", "question", "rationale", "potential_contribution", "confidence"),
}


def resolve_claims(data: dict, labels: dict[str, str]) -> dict:
    resolved = {}
    for group, fields in CLAIMS.items():
        key = "supporting_sources" if group == "gaps" else "sources"
        items = data.get(group)
        resolved[group] = []
        for item in items if isinstance(items, list) else []:
            refs = item.get(key) if isinstance(item, dict) else None
            if not isinstance(refs, list) or not refs or any(not isinstance(x, str) or x not in labels for x in refs):
                continue
            ids = list(dict.fromkeys(labels[x] for x in refs))
            if group == "disagreements" and len(ids) < 2:
                continue
            text = {f: item[f].strip() for f in fields if isinstance(item.get(f), str) and item[f].strip()}
            if fields[0] not in text or any(re.search(r"\bS\d+\b|\x00", v) for v in text.values()):
                continue
            resolved[group].append({**text, key: ids})
    return resolved


def merge_gap_decisions(proposed: list[dict], previous: list[dict]) -> tuple[list[dict], list[dict]]:
    def identity(gap):
        return (" ".join(gap["hypothesis"].casefold().split()), tuple(sorted(set(gap["supporting_sources"]))))

    prior = {identity(g): g for g in previous if g.get("hypothesis") and g.get("supporting_sources")}
    current = {}
    for gap in proposed:
        key = identity(gap)
        if key in current:
            continue
        old = prior.pop(key, {})
        status = old.get("status") or "hypothesis"
        if status == "hypothesis" and old.get("author_validated"):
            status = "accepted"
        current[key] = {**gap, "id": old.get("id") or str(uuid4()), "status": status,
                        "author_validated": status == "accepted", "notes": old.get("notes"),
                        "adopted_question": old.get("adopted_question")}
    unmatched = [*prior.values(), *(g for g in previous if not g.get("hypothesis") or not g.get("supporting_sources"))]
    archived = [g for g in unmatched if g.get("status") in ("accepted", "rejected")
                or g.get("author_validated") or g.get("notes") or g.get("adopted_question")]
    return list(current.values()), archived


async def current_evidence(db: AsyncSession, project: ResearchProject):
    matrix = dict(project.literature_matrix or {})
    stmt = select(ResearchSource).options(defer(ResearchSource.embedding)).where(
        ResearchSource.project_id == project.id, ResearchSource.included.is_(True))
    if "source_ids" in matrix:
        stmt = stmt.where(ResearchSource.id.in_([UUID(s) for s in matrix["source_ids"]]))
    sources = (await db.scalars(stmt.order_by(ResearchSource.relevance_score.desc().nulls_last(),
                                              ResearchSource.id))).all()
    allowed = {str(s.id) for s in sources}
    for group in CLAIMS.keys() - {"gaps"}:
        matrix[group] = [c for c in matrix.get(group, []) if c.get("sources") and set(c["sources"]) <= allowed]
    matrix["rows"] = [r for r in matrix.get("rows", []) if r.get("source_id") in allowed]
    gaps = [{**g, "available": bool(g.get("supporting_sources")) and set(g["supporting_sources"]) <= allowed}
            for g in project.research_gaps or []]
    return matrix, gaps, sources
