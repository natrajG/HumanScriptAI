"""Only selected notes and author-confirmed values may enter outline planning."""

import json
import re
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import AgentRun, SourceDocument
from app.schemas.api import OutlineInputs, RuleCandidate
from app.services.documents import PageText

PATTERNS = {
    "Font size": r"\b\d{1,2}(?:\.\d+)?\s*[- ]?(?:pt|points?)\b",
    "Font": r"\b(?:Times New Roman|Arial|Calibri|Garamond|Cambria)\b",
    "Line spacing": r"\b(?:(?:single|double|1\.5)[ -](?:line[ -])?spac(?:ed|ing)|line spacing[: ]+\d(?:\.\d+)?)\b",
    "Margins": r"\b(?:margins?[: ]+\d+(?:\.\d+)?\s*(?:cm|mm|inches|inch)|"
               r"\d+(?:\.\d+)?[ -]?(?:cm|mm|inches|inch)[ -]margins?)\b",
    "Citation style": r"\b(?:APA(?: [67])?|IEEE|MLA|Chicago|Harvard|Vancouver)\b",
    "Word count": r"\b\d[\d,]*[ -]words?\b",
}


def extract_inputs(pages: list[PageText], purpose: str) -> dict:
    warnings = []
    if any(not p.text.strip() for p in pages):
        warnings.append("Some pages contain no readable text. Check for scans or blank pages; OCR is unavailable.")
    if purpose == "notes":
        text = "\n".join(p.text for p in pages).strip()
        if len(text) > 3000:
            warnings.append("Only the first 3,000 characters of these notes will be used.")
        return {"excerpt": text[:3000], "warnings": warnings}
    candidates = []
    seen = set()
    for page in pages:
        for line in page.text.splitlines():
            for name, pattern in PATTERNS.items():
                for match in re.finditer(pattern, line, re.I):
                    value = match.group()
                    if (name, value.casefold()) in seen or len(value) > 200:
                        continue
                    seen.add((name, value.casefold()))
                    passage = line[max(0, match.start() - 90):match.end() + 90].strip()
                    rule = RuleCandidate(name=name, value=value, page=page.page, passage=passage)
                    candidates.append(rule.model_dump())
                    if len(candidates) == 50:
                        warnings.append("Showing the first 50 suggestions. Check the original for other requirements.")
                        return {"candidates": candidates, "warnings": warnings}
    if not candidates:
        warnings.append("No common formatting rules recognized. Check the original and enter requirements manually.")
    return {"candidates": candidates, "warnings": warnings}


async def applied_rules(db: AsyncSession, project_id: UUID) -> list[dict]:
    params = await db.scalar(select(AgentRun.params).where(
        AgentRun.project_id == project_id, AgentRun.workflow == "outline",
        AgentRun.result["applied_at"].astext.is_not(None),
    ).order_by(AgentRun.result["applied_at"].astext.desc()).limit(1))
    return (params or {}).get("confirmed_rules", []) + (params or {}).get("manual_rules", [])


async def outline_context(db: AsyncSession, project_id: UUID, inputs: OutlineInputs) -> str:
    ids = set(inputs.note_ids) | {rule.document_id for rule in inputs.confirmed_rules}
    docs = {}
    if ids:
        docs = {d.id: d for d in await db.scalars(select(SourceDocument).where(
            SourceDocument.project_id == project_id, SourceDocument.id.in_(ids), SourceDocument.status == "ready",
            SourceDocument.is_style_reference.is_(False),
        ))}
    notes = []
    for note_id in dict.fromkeys(inputs.note_ids):
        doc = docs.get(note_id)
        if not doc or doc.purpose != "notes" or not (doc.outline_data or {}).get("excerpt"):
            raise ValueError("Select ready author notes from this project")
        notes.append(doc.outline_data["excerpt"])
    for rule in inputs.confirmed_rules:
        doc = docs.get(rule.document_id)
        candidate = rule.model_dump(exclude={"document_id"})
        if not doc or doc.purpose != "guidelines" or candidate not in (doc.outline_data or {}).get("candidates", []):
            raise ValueError("Confirm a current guideline suggestion from this project")
    rules = {}
    for rule in [*inputs.confirmed_rules, *inputs.manual_rules]:
        name = rule.name.casefold()
        if name in rules and rules[name].casefold() != rule.value.casefold():
            raise ValueError(f"Resolve conflicting values for {rule.name}")
        rules[name] = rule.value
    if not notes and not rules:
        return ""
    return json.dumps({"author_notes": notes, "confirmed_requirements": rules}, ensure_ascii=False)
