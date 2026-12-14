"""Section writing pipeline (Agents 3 + 4 + 7 + Refiner).

AI output is always returned as a *proposal*; it only enters the manuscript when the author accepts it,
which creates a SectionVersion linked to the AI log entry (AI writing transparency).
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from sqlalchemy import select

from app.agents import prompts
from app.agents.evidence import EvidencePack, build_evidence_pack, ensure_reference, map_citations
from app.agents.outline import EVIDENCE_HEAVY_KEYS, TECHNICAL_KEYS
from app.agents.runtime import Deps, project_brief
from app.models import AIGenerationLog, ResearchSection
from app.services.export.html_blocks import html_to_text, text_to_html
from app.services.llm.base import LLMRequest, Message
from app.services.quality.metrics import analyze_text, word_count

TEXT_ACTIONS = {"generate", "regenerate", "expand", "summarize", "improve_clarity", "refine"}
ACTION_GUIDE = {
    "generate": "Write the complete section from the outline, author notes and evidence.",
    "regenerate": "Write a fresh alternative draft of the complete section with a different structure, "
                  "keeping all facts grounded in the evidence.",
    "expand": "Expand the passage with deeper explanation, reasoning and evidence-backed detail. Do not pad.",
    "summarize": "Condense the passage to roughly half its length, keeping key claims and their citations.",
    "improve_clarity": "Rewrite the passage for clarity and logical flow: one idea per paragraph, explicit "
                       "transitions, precise terms, no redundancy. Preserve meaning and citations.",
    "refine": "Refine the passage for natural academic style and the author's voice: vary sentence structure as "
              "the argument requires, remove filler and repetition, keep terminology consistent.",
}


@dataclass
class PreparedWrite:
    request: LLMRequest
    pack: EvidencePack
    source_text: str | None


def _section_context(sections: list[ResearchSection], current: ResearchSection) -> str:
    lines = []
    for s in sections:
        if s.id == current.id or not s.content_text.strip():
            continue
        words = s.content_text.split()
        lines.append(f"- {s.title}: {' '.join(words[:70])}{' …' if len(words) > 70 else ''}")
    return "\n".join(lines) or "(no other sections drafted yet)"


async def prepare_write(d: Deps, section: ResearchSection, action: str, instructions: str | None = None,
                        selection: str | None = None) -> PreparedWrite:
    if action not in TEXT_ACTIONS:
        raise ValueError(f"Unsupported writing action {action}")
    p = d.project
    sections = (await d.db.scalars(select(ResearchSection).where(ResearchSection.project_id == p.id)
                                   .order_by(ResearchSection.position))).all()
    source_text = selection or (section.content_text if action not in ("generate", "regenerate") else None)
    if action in ("expand", "summarize", "improve_clarity", "refine") and not (source_text or "").strip():
        raise ValueError("There is no text to work on. Write or generate the section first.")
    query = f"{p.title}. {section.title}. {section.guidance or ''} {(source_text or '')[:500]}"
    pack = await build_evidence_pack(d.db, p, query, max_sources=12 if section.key in EVIDENCE_HEAVY_KEYS else 8)

    tech_brief = ""
    if action == "generate" and section.key in TECHNICAL_KEYS and section.author_notes:
        data = await d.ask_json(
            "technical_specialist", "technical_brief", prompts.TECHNICAL_SPECIALIST,
            f"{project_brief(p)}\nSection: {section.title}\nAuthor notes:\n{section.author_notes}\n\n"
            "List the key technical elements the section must explain precisely, and any implementation details "
            'that are missing from the author notes. Return JSON: {"elements": ["..."], "missing": ["..."]}',
            tier="light", max_tokens=700,
        )
        if isinstance(data, dict):
            tech_brief = ("Technical elements to explain: " + "; ".join(map(str, data.get("elements", []))) +
                          "\nMissing details (insert [AUTHOR INPUT NEEDED: ...] placeholders): " +
                          "; ".join(map(str, data.get("missing", []))))

    target = section.word_target or 500
    if action == "summarize":
        target = max(80, word_count(source_text or "") // 2)
    elif action == "expand":
        target = int(word_count(source_text or "") * 1.6) + 80
    elif action in ("improve_clarity", "refine"):
        target = word_count(source_text or "")

    experimental_rule = ""
    if section.key in ("experiments", "discussion", "abstract", "conclusion"):
        experimental_rule = ("\nIMPORTANT: Report only results that appear in the author notes. If no results are "
                             "provided, describe the planned evaluation design and insert "
                             "[AUTHOR INPUT NEEDED: results] placeholders instead of numbers.")
    if section.key == "abstract":
        experimental_rule += "\nWrite a single paragraph abstract of at most 250 words without citations."

    user = f"""{project_brief(p)}

{prompts.voice_instructions(p.voice_profile)}

SECTION: {section.title}
Outline guidance:
{section.guidance or '(none)'}

Author-supplied notes, facts and results (authoritative):
{section.author_notes or '(none provided)'}

Other sections (for continuity; do not repeat them):
{_section_context(sections, section)}

{tech_brief}

EVIDENCE (cite only with these labels):
{pack.render()}

TASK: {ACTION_GUIDE[action]}
Target length: about {target} words.{experimental_rule}
{f'Additional author instructions: {instructions}' if instructions else ''}
"""
    if source_text:
        user += f"\n\nPASSAGE TO WORK ON:\n\"\"\"\n{source_text}\n\"\"\"\n"
        if "[@" in source_text:
            user += "Keep existing [@key] citation markers verbatim on the claims they support.\n"
    user += "\nReturn only the section text."
    system = prompts.REFINER if action == "refine" else prompts.ACADEMIC_WRITER
    tier = "standard" if action in ("summarize", "improve_clarity", "refine") else "heavy"
    req = LLMRequest(messages=[Message("system", system), Message("user", user)], tier=tier,
                     temperature=0.55 if action == "regenerate" else 0.4,
                     max_tokens=min(4096, int(target * 2.2) + 300), task=f"section_{action}")
    return PreparedWrite(req, pack, source_text)


_PREAMBLE = re.compile(r"^(?:here(?:'s| is)[^\n]*:|sure[^\n]*:)\s*\n", re.I)


async def finalize_write(d: Deps, section: ResearchSection, raw_text: str, prepared: PreparedWrite,
                         log_entry: AIGenerationLog | None) -> dict:
    text = _PREAMBLE.sub("", raw_text.strip())
    text = re.sub(rf"^#+\s*{re.escape(section.title)}\s*\n", "", text, flags=re.I)
    text, used_keys, invalid = await map_citations(d.db, d.project.id, text, prepared.pack)
    html = text_to_html(text)
    plain = html_to_text(html)
    report = analyze_text(plain, d.project.voice_profile)
    placeholders = re.findall(r"\[(?:AUTHOR INPUT NEEDED|CITATION NEEDED)[^\]]*\]", plain)
    await d.db.commit()
    return {
        "html": html, "text": plain, "word_count": word_count(plain), "cited_keys": used_keys,
        "invalid_citation_labels": invalid, "placeholders": placeholders,
        "quality": report.dict(), "ai_log_id": str(log_entry.id) if log_entry else None,
        "sources": [{"label": i.label, "source_id": str(i.source.id), "title": i.source.title}
                    for i in prepared.pack.items],
    }


async def technical_review(d: Deps, section: ResearchSection) -> dict:
    data = await d.ask_json(
        "technical_specialist", "technical_review", prompts.TECHNICAL_SPECIALIST,
        f"{project_brief(d.project)}\nSection: {section.title}\nAuthor notes: {section.author_notes or '(none)'}\n\n"
        f"Text:\n\"\"\"\n{section.content_text[:12000]}\n\"\"\"\n\n"
        "Review technical accuracy and consistency. Return JSON: {\"issues\": [{\"severity\": \"major|minor|info\", "
        "\"category\": \"accuracy|consistency|missing_detail|terminology|clarity\", \"excerpt\": \"exact quote\", "
        "\"problem\": \"...\", \"suggestion\": \"...\"}], \"missing_details\": [\"...\"], \"summary\": \"...\"}",
        tier="heavy", max_tokens=2000, contribution="reviewed",
    )
    return data if isinstance(data, dict) else {"issues": []}


async def citation_suggestions(d: Deps, section: ResearchSection) -> dict:
    pack = await build_evidence_pack(d.db, d.project, f"{section.title}. {section.content_text[:1500]}", 10)
    if not pack.items:
        return {"suggestions": [], "note": "No sources in the literature library yet."}
    data = await d.ask_json(
        "citation_verifier", "citation_suggestions", prompts.CITATION_VERIFIER,
        f"Text:\n\"\"\"\n{section.content_text[:10000]}\n\"\"\"\n\nAvailable evidence:\n{pack.render()}\n\n"
        "Identify sentences that make claims about prior work or facts and need a citation. For each, propose "
        "a source label ONLY if the evidence clearly supports the claim; otherwise use null. Return JSON: "
        '{"suggestions": [{"sentence": "exact sentence", "label": "S1" | null, "support": '
        '"supported|partially_supported", "reason": "..."}]}',
        tier="standard", max_tokens=1800, contribution="suggested",
    )
    out = []
    labels = pack.by_label()
    for s in (data.get("suggestions", []) if isinstance(data, dict) else []):
        if not isinstance(s, dict) or not s.get("sentence"):
            continue
        item = labels.get(s.get("label") or "")
        entry = {"sentence": s["sentence"], "reason": s.get("reason"), "support": s.get("support")}
        if item:
            ref = await ensure_reference(d.db, d.project.id, item.source)
            entry.update(cite_key=ref.cite_key, reference_id=str(ref.id), source_title=item.source.title,
                         doi=item.source.doi, url=item.source.url)
        out.append(entry)
    await d.db.commit()
    return {"suggestions": out}
