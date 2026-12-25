"""Read-only checks against saved manuscript data; no model calls or inferred approvals."""

import json
import re
from collections import defaultdict

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.agents.coverage import digest, ordered_sections, questions_hash, section_manifest, stale_sections
from app.models import (
    AssessmentJob,
    AssessmentSnapshot,
    Citation,
    EvidenceClaim,
    Reference,
    ResearchProject,
    SourceDocument,
    User,
    WritingReview,
)
from app.services.assets import PLACEMENT
from app.services.export.html_blocks import cite_keys_in_order
from app.services.export.templates import get_template
from app.services.outline_inputs import applied_rules
from app.services.quality.metrics import word_count
from app.services.section_tree import UNNUMBERED, OutlineEntry

PLACEHOLDER = re.compile(r"\[(?:AUTHOR INPUT NEEDED|CITATION NEEDED|FIGURE OMITTED)[^\]\n]{0,150}\]?", re.I)


async def planning_rules(db: AsyncSession, project: ResearchProject) -> list[dict]:
    rules = await applied_rules(db, project.id)
    docs = await db.scalars(select(SourceDocument).where(
        SourceDocument.project_id == project.id, SourceDocument.purpose == "guidelines",
    ).order_by(SourceDocument.created_at, SourceDocument.id))
    result = []
    matched = set()
    for doc in docs:
        candidates = (doc.outline_data or {}).get("candidates", []) if doc.status == "ready" else []
        if not candidates:
            result.append({"name": doc.filename, "value": "Check original document", "status": "unassessed"})
        for candidate in candidates:
            rule = {**candidate, "document_id": str(doc.id)}
            confirmed = rule in rules
            if confirmed:
                matched.add(rules.index(rule))
            result.append({"name": candidate["name"], "value": candidate["value"],
                           "source": f"{doc.filename}, p. {candidate['page']}",
                           "status": "confirmed for planning" if confirmed else "unconfirmed"})
    for i, rule in enumerate(rules):
        if i not in matched:
            status = "source unavailable or changed" if "document_id" in rule else "manual planning rule"
            result.append({"name": rule["name"], "value": rule["value"], "status": status})
    return result


async def submission_checklist(db: AsyncSession, project: ResearchProject) -> dict:
    entries = await ordered_sections(db, project)
    references = list(await db.scalars(select(Reference).where(
        Reference.project_id == project.id).order_by(Reference.cite_key)))
    return await check_manuscript(db, project, entries, references)


async def check_manuscript(db: AsyncSession, project: ResearchProject, entries: list[OutlineEntry],
                           references: list[Reference]) -> dict:
    pid = project.id
    manifest = section_manifest(entries)
    template = get_template(project.template)
    refs = {r.cite_key: r for r in references}
    review = await db.scalar(select(WritingReview).where(
        WritingReview.project_id == pid, WritingReview.kind == "coverage"
    ).order_by(WritingReview.created_at.desc()).limit(1))
    stale = set(stale_sections(review.metrics, manifest)) if review else set()
    questions_changed = bool(review and review.metrics["questions_hash"] != questions_hash(project))
    batches = defaultdict(list)
    if review:
        for batch in review.metrics["batches"]:
            batches[batch["section_id"]].append(batch["status"])

    issues, sections = [], []

    def add(group, message, target, key=None):
        issues.append({"group": group, "message": message, "target": target, "key": str(key) if key else None})

    claims = defaultdict(list)
    rows = await db.execute(select(Citation, EvidenceClaim).outerjoin(
        EvidenceClaim, EvidenceClaim.id == Citation.claim_id
    ).where(Citation.project_id == pid).order_by(Citation.id))
    for citation, claim in rows:
        if (claim and claim.project_id == pid and claim.section_id == citation.section_id
                and claim.reference_id == citation.reference_id):
            claims[citation.section_id, citation.reference_id].append(claim)

    cited = set()
    broken_citations = 0
    support = []
    for entry in entries:
        s = entry.section
        sid = str(s.id)
        words = word_count(s.content_text)
        states = batches[sid]
        if not s.content_text.strip():
            status = "skipped (empty)"
        elif not review or not states:
            status = "not assessed"
        elif sid in stale or questions_changed:
            status = "stale"
        elif "failed" in states:
            status = "failed"
        elif "pending" in states:
            status = "unfinished"
        else:
            status = "reviewed"
        sections.append({"id": sid, "title": entry.title, "version": s.version, "words": words,
                         "coverage": status, "reviewed": states.count("reviewed"), "batches": len(states)})
        if PLACEMENT.search(s.content_html):
            add("Figures and tables", f"{entry.title}: verify visuals, labels and permissions manually. "
                "Text review does not inspect image or table contents.", "write", sid)
        if s.key not in UNNUMBERED or s.key == "abstract":
            if not s.content_text.strip():
                add("Content", f"{entry.title}: no text of its own. Check whether this is intentional.", "write", sid)
            elif words < 30:
                add("Content", f"{entry.title}: fewer than 30 words. Check completeness.", "write", sid)
        if s.key == "abstract":
            if template.abstract_max_words and words > template.abstract_max_words:
                add("Layout", f"Abstract exceeds {template.abstract_max_words} words.", "write", sid)
            if "[@" in s.content_text:
                add("Layout", "Check whether citations are allowed in the abstract.", "write", sid)
        for marker in PLACEHOLDER.findall(s.content_text):
            add("Content", f"{entry.title}: {marker}", "write", sid)
        if "Unresolved citations:" in (s.author_notes or ""):
            add("Citations", f"{entry.title}: check imported plain-text citations.", "write", sid)
        if s.key == "keywords" or (s.key == "references" and project.paper_type != "thesis"):
            continue
        if s.key == "references" and s.content_text.strip():
            add("Citations", "Check manual bibliography text against generated entries.", "write", sid)
        for key in cite_keys_in_order(s.content_html):
            cited.add(key)
            ref = refs.get(key)
            if not ref:
                broken_citations += 1
                add("Citations", f"{entry.title}: unresolved citation [{key}].", "write", sid)
                continue
            linked = claims[s.id, ref.id]
            if not linked:
                add("Claim support", f"{entry.title}: no current evidence mapping for [{key}].", "write", sid)
            for claim in linked:
                support.append((str(claim.id), str(claim.updated_at), claim.status, claim.source_passage))
                if not claim.source_passage or claim.status not in ("author_verified", "supported"):
                    reason = claim.status.replace("_", " ")
                    if not claim.source_passage:
                        reason += "; no linked passage"
                    add("Claim support", f"{entry.title} [{key}] · {reason}: {claim.claim_text[:180]}",
                        "evidence", claim.id)
    for key, ref in refs.items():
        if key not in cited:
            add("Citations", f"[{key}] is not cited in the exported manuscript.", "reference", key)
        if ref.verification_status != "verified":
            doi = ref.doi or "no DOI recorded"
            add("Reference metadata", f"[{key}] · {doi}: {ref.verification_status.replace('_', ' ')}", "reference", key)
    if not refs:
        add("Citations", "No linked bibliography entries. Check whether references are needed.", "reference")
    if not any(e.role not in UNNUMBERED and e.section.content_text.strip() for e in entries):
        add("Content", "No manuscript body text.", "write")
    for key in template.required_sections:
        if key not in {e.section.key for e in entries} and not (key == "references" and refs):
            add("Layout", f"{template.name}: missing {key.replace('_', ' ')} section.", "write")
    if not template.accepts_style(project.citation_style):
        add("Layout", f"{project.citation_style.upper()} differs from {template.name}'s citation style.", "plan")
    if template.keywords_min is not None and template.keywords_max is not None:
        if not template.keywords_min <= len(project.keywords) <= template.keywords_max:
            bounds = f"{template.keywords_min}–{template.keywords_max}"
            add("Layout", f"{template.name}: expected {bounds} keywords.", "plan")
    if not project.objectives or not project.research_questions:
        add("Content", "Check the research plan: objectives or research questions are missing.", "plan")

    indicators = await db.execute(select(
        AssessmentJob.id, AssessmentJob.snapshot_id, AssessmentSnapshot.title, AssessmentJob.finished_at
    ).join(AssessmentSnapshot).where(
        AssessmentSnapshot.project_id == pid, AssessmentJob.engine == "indicators", AssessmentJob.status == "succeeded"
    ).order_by(AssessmentJob.finished_at.desc()).limit(10))
    rules = await planning_rules(db, project)
    revision = digest(json.dumps([
        manifest, project.title, project.domain, project.topic, project.problem_statement,
        project.objectives, project.research_questions, project.keywords, project.target_word_count,
        project.venue, project.paper_type, project.thesis_profile, project.template, project.citation_style,
        rules, [(str(r.id), str(r.updated_at)) for r in refs.values()], support, issues,
    ], sort_keys=True))
    judgment = await db.scalar(select(WritingReview).where(
        WritingReview.project_id == pid, WritingReview.kind == "scientific_judgment"
    ).order_by(WritingReview.created_at.desc()).limit(1))
    reviewer = None
    if judgment and judgment.created_by:
        reviewer = await db.scalar(select(User.full_name).where(User.id == judgment.created_by))
    return {
        "revision": revision, "sections": sections, "issues": issues, "broken_citations": broken_citations,
        "rules": rules, "layout": template.name, "style": project.citation_style,
        "review": None if not review else {"id": review.id, "status": review.metrics["status"],
                                           "stale": bool(stale or questions_changed)},
        "references": len(refs), "verified": sum(r.verification_status == "verified" for r in refs.values()),
        "mapped": len(support), "indicators": [dict(row) for row in indicators.mappings()],
        "judgment": None if not judgment else {
            "outcome": judgment.metrics["outcome"], "note": judgment.summary, "reviewer": reviewer,
            "date": judgment.created_at, "stale": judgment.metrics["revision"] != revision,
        },
    }
