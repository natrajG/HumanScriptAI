"""Quality Assurance workflow (Agents 5, 6, 7, 8, 9) as a parallel LangGraph fan-out.

Scores are computed from explicit checklists or deterministic metrics:
- LLM reviewers answer fixed checklist items (met / not_met / not_applicable) with quoted evidence;
  score = met / (met + not_met) x 100. The LLM never outputs a numeric score.
- Writing, citation, completeness and formatting scores are fully deterministic.
"""

from __future__ import annotations

import operator
import re
from typing import Annotated, Any, TypedDict

from langchain_core.runnables import RunnableConfig
from langgraph.graph import END, START, StateGraph
from sqlalchemy import select

from app.agents import prompts
from app.agents.runtime import Deps, deps_of, isolated, project_brief
from app.models import EvidenceClaim, Reference, ResearchSection, WritingReview
from app.services.export.html_blocks import cite_keys_in_order
from app.services.export.templates import get_template
from app.services.quality.metrics import analyze_text, safe_mean, section_coverage, word_count
from app.services.section_tree import OutlineEntry, outline_entries

CHECKLISTS: dict[str, list[tuple[str, str]]] = {
    "methodology": [
        ("M1", "The research design is clearly described and appropriate for the research questions."),
        ("M2", "Datasets or study materials are described (origin, size, selection, preprocessing)."),
        ("M3", "Baselines or comparison conditions are defined and justified."),
        ("M4", "Evaluation metrics are defined and their choice is justified."),
        ("M5", "The protocol is reproducible (parameters, environment, procedures are specified)."),
        ("M6", "Assumptions are stated explicitly and justified."),
        ("M7", "Threats to validity or methodological limitations are acknowledged."),
    ],
    "statistical": [
        ("S1", "Every reported number is traceable to author-supplied data or a citation."),
        ("S2", "Each reported metric is defined unambiguously."),
        ("S3", "Comparisons report variability (std, CI) or significance testing where needed."),
        ("S4", "Conclusions are proportional to the statistical evidence (no over-claiming)."),
        ("S5", "Formulas are correct and all variables are defined."),
    ],
    "technical": [
        ("T1", "System or framework components and their interactions are described precisely."),
        ("T2", "Algorithms or procedures are specified unambiguously (inputs, steps, outputs)."),
        ("T3", "Technical terminology is accurate and used consistently."),
        ("T4", "There are no technical contradictions between sections."),
        ("T5", "Complexity, scalability or performance considerations are addressed where relevant."),
    ],
    "logic": [
        ("L1", "The stated research questions or objectives are addressed in the body of the paper."),
        ("L2", "Contributions claimed in the introduction match what is delivered and concluded."),
        ("L3", "Claims in the abstract are supported in the body."),
        ("L4", "There are no contradictory statements across sections."),
        ("L5", "Sections progress logically, each building on the previous."),
    ],
}


def merge_dicts(a: dict, b: dict) -> dict:
    return {**a, **b}


class ReviewState(TypedDict, total=False):
    scores: Annotated[dict[str, Any], merge_dicts]
    details: Annotated[dict[str, Any], merge_dicts]
    issues: Annotated[list[dict[str, Any]], operator.add]


async def _sections(d: Deps) -> list[OutlineEntry]:
    rows = (await d.db.scalars(select(ResearchSection).where(ResearchSection.project_id == d.project.id)
                               .order_by(ResearchSection.position))).all()
    return outline_entries(rows, d.project.paper_type == "thesis")


def _paper_text(sections: list[OutlineEntry], keys: set[str] | None = None, max_words: int = 5000) -> str:
    parts, total = [], 0
    for s in sections:
        if keys and s.role not in keys and s.section.key not in keys:
            continue
        words = s.section.content_text.split()
        if not words:
            continue
        take = words[: max(0, max_words - total)]
        total += len(take)
        parts.append(f"## {s.title}\n{' '.join(take)}")
        if total >= max_words:
            break
    return "\n\n".join(parts)


async def _checklist(d: Deps, name: str, agent: str, system: str, text: str) -> tuple[int | None, list, list]:
    items = CHECKLISTS[name]
    if not text.strip():
        return None, [], [{"category": name, "severity": "major", "message": "No relevant text to review."}]
    listing = "\n".join(f"{i}: {c}" for i, c in items)
    data = await d.ask_json(
        agent, f"qa_{name}", system,
        f"{project_brief(d.project)}\n\nManuscript excerpt:\n\"\"\"\n{text}\n\"\"\"\n\nChecklist:\n{listing}\n\n"
        "Assess each item strictly from the text. Return JSON: {\"items\": [{\"id\": \"M1\", "
        "\"status\": \"met|not_met|not_applicable\", \"evidence\": \"short exact quote or why missing\", "
        "\"suggestion\": \"specific correction if not met\"}]}",
        tier="standard", max_tokens=1800, contribution="reviewed",
    )
    results = []
    valid = {i for i, _ in items}
    for it in (data.get("items", []) if isinstance(data, dict) else []):
        if isinstance(it, dict) and it.get("id") in valid:
            st = it.get("status") if it.get("status") in ("met", "not_met", "not_applicable") else "not_met"
            results.append({**it, "status": st, "criterion": dict(items)[it["id"]]})
    answered = {r["id"] for r in results}
    for i, c in items:
        if i not in answered:
            results.append({"id": i, "criterion": c, "status": "not_met", "evidence": "Not assessed by reviewer.",
                            "suggestion": None})
    met = sum(1 for r in results if r["status"] == "met")
    not_met = sum(1 for r in results if r["status"] == "not_met")
    score = round(100 * met / (met + not_met)) if met + not_met else None
    issues = [{"category": name, "severity": "major" if name in ("statistical", "methodology") else "minor",
               "message": f"{r['id']}: {r['criterion']}", "excerpt": r.get("evidence"),
               "suggestion": r.get("suggestion")} for r in results if r["status"] == "not_met"]
    return score, sorted(results, key=lambda r: r["id"]), issues


@isolated
async def writing_node(state: ReviewState, d: Deps) -> ReviewState:
    await d.progress("writing", "Academic Quality Reviewer: computing writing metrics")
    sections = await _sections(d)
    per, issues, weighted, wsum = {}, [], 0.0, 0
    for entry in sections:
        s = entry.section
        if s.key in ("keywords", "references") or word_count(s.content_text) < 30:
            continue
        rep = analyze_text(s.content_text, d.project.voice_profile)
        per[entry.title] = rep.scores
        n = rep.metrics["word_count"]
        if rep.scores.get("overall") is not None:
            weighted += rep.scores["overall"] * n
            wsum += n
        for i in rep.issues:
            issues.append({**i.dict(), "section": entry.title})
    score = round(weighted / wsum) if wsum else None
    return {"scores": {"writing_quality": score}, "details": {"writing_quality": {"per_section": per}},
            "issues": issues}


@isolated
async def methodology_node(state: ReviewState, d: Deps) -> ReviewState:
    await d.progress("methodology", "Methodology Reviewer assessing design and reproducibility")
    text = _paper_text(await _sections(d), {"methodology", "architecture", "experiments", "limitations"})
    score, items, issues = await _checklist(d, "methodology", "methodology_reviewer", prompts.METHODOLOGY_REVIEWER,
                                            text)
    return {"scores": {"methodology_quality": score}, "details": {"methodology_quality": {"checklist": items}},
            "issues": issues}


@isolated
async def statistical_node(state: ReviewState, d: Deps) -> ReviewState:
    sections = await _sections(d)
    text = _paper_text(sections, {"experiments", "findings", "discussion", "abstract", "conclusion"})
    if not re.search(r"\d+(?:\.\d+)?\s*%|\bp\s*[<=>]|\baccuracy\b|\bF1\b|\bmean\b|\bstd\b", text, re.I):
        return {"details": {"statistics": {"note": "No quantitative results reported; statistical review N/A."}}}
    await d.progress("statistics", "Statistical Reviewer validating reported metrics")
    score, items, issues = await _checklist(d, "statistical", "statistical_reviewer", prompts.STATISTICAL_REVIEWER,
                                            text)
    return {"details": {"statistics": {"checklist": items, "score": score}}, "issues": issues}


@isolated
async def technical_node(state: ReviewState, d: Deps) -> ReviewState:
    await d.progress("technical", "Technical Research Specialist checking technical correctness")
    text = _paper_text(await _sections(d), {"background", "methodology", "architecture", "experiments"})
    score, items, issues = await _checklist(d, "technical", "technical_specialist", prompts.TECHNICAL_SPECIALIST,
                                            text)
    return {"scores": {"technical_correctness": score},
            "details": {"technical_correctness": {"checklist": items}}, "issues": issues}


@isolated
async def logic_node(state: ReviewState, d: Deps) -> ReviewState:
    await d.progress("logic", "Quality Reviewer checking logical consistency")
    sections = await _sections(d)
    text = _paper_text(sections, {"abstract", "introduction", "objectives", "problem_statement", "conclusion",
                                  "discussion"}, max_words=4500)
    score, items, issues = await _checklist(d, "logic", "quality_reviewer", prompts.QUALITY_REVIEWER, text)
    all_text = "\n\n".join(s.section.content_text for s in sections)
    term = analyze_text(all_text).scores.get("terminology_consistency") if word_count(all_text) > 30 else None
    combined = safe_mean([score, term]) if score is not None else term
    return {"scores": {"logical_consistency": combined},
            "details": {"logical_consistency": {"checklist": items, "terminology_consistency": term}},
            "issues": issues}


SUPPORT_LABELS = ("supported", "partially_supported", "unsupported", "contradicted")


def claim_support_prompt(pairs: list[tuple[str, str]]) -> str:
    """Shared by the review workflow and the factual-grounding evaluation suite."""
    listing = "\n\n".join(f"[{i}] CLAIM: {claim}\nSOURCE PASSAGE: {passage[:900]}"
                          for i, (claim, passage) in enumerate(pairs))
    return (f"For each claim, judge whether the source passage supports it.\n\n{listing}\n\nReturn JSON: "
            '{"results": [{"index": 0, "support": "supported|partially_supported|unsupported|contradicted", '
            '"reason": "..."}]}')


@isolated
async def citation_node(state: ReviewState, d: Deps) -> ReviewState:
    await d.progress("citations", "Citation Verification Specialist checking claim support")
    refs = (await d.db.scalars(select(Reference).where(Reference.project_id == d.project.id))).all()
    claims = (await d.db.scalars(select(EvidenceClaim).where(EvidenceClaim.project_id == d.project.id))).all()
    issues = []
    # LLM support check for claims not yet assessed (bounded for cost/latency)
    pending = [c for c in claims if c.status == "needs_review" and c.source_passage][:12]
    if pending:
        data = await d.ask_json(
            "citation_verifier", "claim_support", prompts.CITATION_VERIFIER,
            claim_support_prompt([(c.claim_text, c.source_passage) for c in pending]),
            tier="standard", max_tokens=1500, contribution="reviewed",
        )
        for r in (data.get("results", []) if isinstance(data, dict) else []):
            idx = r.get("index")
            if isinstance(idx, int) and 0 <= idx < len(pending) and r.get("support") in SUPPORT_LABELS:
                pending[idx].status = r["support"]
                pending[idx].notes = r.get("reason")
        await d.db.commit()
    for c in claims:
        if c.status in ("unsupported", "contradicted"):
            issues.append({"category": "citation", "severity": "major",
                           "message": f"Cited source does not support the claim ({c.status}).",
                           "excerpt": c.claim_text[:240], "suggestion": c.notes})
    for r in refs:
        if r.verification_status in ("not_found", "suspicious", "mismatch"):
            issues.append({"category": "citation", "severity": "major",
                           "message": f"Reference '{r.cite_key}' failed verification ({r.verification_status}).",
                           "suggestion": "; ".join((r.verification_details or {}).get("problems", []))})
    verified_ratio = (sum(1 for r in refs if r.verification_status == "verified") / len(refs)) if refs else None
    weights = {"supported": 1, "author_verified": 1, "partially_supported": 0.5, "needs_review": 0.5,
               "unsupported": 0, "contradicted": 0}
    support_ratio = (sum(weights.get(c.status, 0.5) for c in claims) / len(claims)) if claims else None
    parts = [(verified_ratio, 0.5), (support_ratio, 0.5)]
    avail = [(v, w) for v, w in parts if v is not None]
    score = round(100 * sum(v * w for v, w in avail) / sum(w for _, w in avail)) if avail else None
    return {"scores": {"citation_accuracy": score},
            "details": {"citation_accuracy": {
                "references": len(refs), "verified_ratio": verified_ratio, "claims": len(claims),
                "support_ratio": support_ratio,
                "criteria": "50% share of references verified against Crossref/OpenAlex + 50% weighted share of "
                            "citation claims supported by their source passage."}},
            "issues": issues}


@isolated
async def completeness_node(state: ReviewState, d: Deps) -> ReviewState:
    sections = await _sections(d)
    prose = [s for s in sections if s.role not in ("keywords", "references")]
    cov = section_coverage([{"title": s.title, "content_text": s.section.content_text} for s in prose],
                           d.project.target_word_count)
    placeholders = sum(len(re.findall(r"\[(?:AUTHOR INPUT NEEDED|CITATION NEEDED)", s.section.content_text))
                       for s in sections)
    checks = {
        "sections_drafted": 1 - len(cov["empty_sections"]) / max(1, len(prose)),
        "length_vs_target": (cov["length_score"] or 0) / 100,
        "objectives_defined": 1.0 if d.project.objectives else 0.0,
        "research_questions_defined": 1.0 if d.project.research_questions else 0.0,
        "no_open_placeholders": 1.0 if placeholders == 0 else max(0.0, 1 - placeholders / 10),
    }
    score = round(100 * sum(checks.values()) / len(checks))
    issues = [{"category": "completeness", "severity": "major", "message": f"Section '{t}' is empty or too short."}
              for t in cov["empty_sections"]]
    if placeholders:
        issues.append({"category": "completeness", "severity": "major",
                       "message": f"{placeholders} open [AUTHOR INPUT NEEDED]/[CITATION NEEDED] placeholders."})
    return {"scores": {"research_completeness": score},
            "details": {"research_completeness": {"checks": checks, **cov, "placeholders": placeholders}},
            "issues": issues}


@isolated
async def formatting_node(state: ReviewState, d: Deps) -> ReviewState:
    t = get_template(d.project.template)
    sections = await _sections(d)
    by_key = {s.section.key: s.section for s in sections}
    refs = {r.cite_key: r for r in (await d.db.scalars(
        select(Reference).where(Reference.project_id == d.project.id))).all()}
    cited = [k for s in sections for k in cite_keys_in_order(s.section.content_html)]
    checks: dict[str, bool] = {}
    issues = []
    abs_words = word_count(by_key["abstract"].content_text) if "abstract" in by_key else 0
    checks["abstract_present"] = abs_words > 0
    if t.abstract_max_words is not None:
        checks["abstract_within_limit"] = 0 < abs_words <= t.abstract_max_words
    if t.abstract_max_words is not None and abs_words > t.abstract_max_words:
        issues.append({"category": "formatting", "severity": "minor",
                       "message": f"Abstract has {abs_words} words; {t.name} allows {t.abstract_max_words}."})
    if "abstract" in by_key and "[@" in by_key["abstract"].content_text:
        checks["abstract_without_citations"] = False
        issues.append({"category": "formatting", "severity": "minor", "message": "Abstract should not cite sources."})
    else:
        checks["abstract_without_citations"] = True
    kw = len(d.project.keywords or [])
    if t.keywords_min is not None and t.keywords_max is not None:
        checks["keywords_count"] = t.keywords_min <= kw <= t.keywords_max
    if checks.get("keywords_count") is False:
        issues.append({"category": "formatting", "severity": "minor",
                       "message": f"{kw} keywords; {t.name} expects {t.keywords_min}-{t.keywords_max}."})
    missing = sorted({k for k in cited if k not in refs})
    checks["all_citations_resolve"] = not missing
    if missing:
        issues.append({"category": "formatting", "severity": "major",
                       "message": f"Citations without reference entries: {', '.join(missing)}"})
    uncited = [k for k in refs if k not in set(cited)]
    checks["no_uncited_references"] = not uncited
    if uncited:
        issues.append({"category": "formatting", "severity": "minor",
                       "message": f"{len(uncited)} references are not cited in the text."})
    for key in ("introduction", "conclusion"):
        checks[f"{key}_present"] = sum(word_count(s.section.content_text) for s in sections if s.role == key) > 30
    if t.citation_style != "flexible":
        checks["citation_style_matches_template"] = t.accepts_style(d.project.citation_style)
    if checks.get("citation_style_matches_template") is False:
        issues.append({"category": "formatting", "severity": "minor",
                       "message": f"Citation style '{d.project.citation_style}' differs from {t.name} default "
                                  f"'{t.citation_style}'."})
    score = round(100 * sum(checks.values()) / len(checks))
    return {"scores": {"formatting_compliance": score},
            "details": {"formatting_compliance": {"template": t.name, "checks": checks,
                                                  "ai_disclosure_policy": t.ai_disclosure}},
            "issues": issues}


async def aggregate(state: ReviewState, config: RunnableConfig) -> ReviewState:
    d = deps_of(config)
    scores = state.get("scores", {})
    scores["overall"] = safe_mean([v for k, v in scores.items() if k != "overall"])
    sev = {"major": 0, "minor": 1, "info": 2}
    issues = sorted(state.get("issues", []), key=lambda i: sev.get(i.get("severity", "info"), 3))
    majors = sum(1 for i in issues if i.get("severity") == "major")
    review = WritingReview(
        project_id=d.project.id, kind="full_qa", scores=scores, metrics=state.get("details", {}), issues=issues,
        summary=f"{majors} major and {len(issues) - majors} other issues. Scores are computed from explicit "
                "criteria listed in each category's details.",
        created_by=d.user_id,
    )
    d.db.add(review)
    await d.db.commit()
    await d.progress("done", "Quality report ready")
    return {"scores": scores, "details": {"review_id": str(review.id)}}


def build_review_graph():
    g = StateGraph(ReviewState)
    nodes = {
        "writing": writing_node, "methodology": methodology_node, "statistics": statistical_node,
        "technical": technical_node, "logic": logic_node, "citations": citation_node,
        "completeness": completeness_node, "formatting": formatting_node,
    }
    for name, fn in nodes.items():
        g.add_node(name, fn)
        g.add_edge(START, name)
        g.add_edge(name, "aggregate")
    g.add_node("aggregate", aggregate)
    g.add_edge("aggregate", END)
    return g.compile()


review_graph = build_review_graph()


async def review_section(d: Deps, section: ResearchSection) -> WritingReview:
    """Quick per-section review: deterministic metrics + Quality Reviewer suggestions."""
    rep = analyze_text(section.content_text, d.project.voice_profile)
    issues = [i.dict() for i in rep.issues]
    if word_count(section.content_text) >= 60:
        data = await d.ask_json(
            "quality_reviewer", "section_review", prompts.QUALITY_REVIEWER,
            f"{project_brief(d.project)}\nSection: {section.title}\nText:\n\"\"\"\n{section.content_text[:9000]}\n"
            "\"\"\"\n\nGive up to 6 specific, actionable improvements on argument strength, clarity, logical flow, "
            "and evidence. Quote the exact excerpt each refers to. Return JSON: {\"suggestions\": [{\"category\": "
            "\"argument|clarity|flow|evidence|tone\", \"excerpt\": \"...\", \"suggestion\": \"...\"}]}",
            tier="standard", max_tokens=1200, contribution="reviewed",
        )
        for s in (data.get("suggestions", []) if isinstance(data, dict) else [])[:6]:
            if isinstance(s, dict) and s.get("suggestion"):
                issues.append({"category": s.get("category", "clarity"), "severity": "info",
                               "message": s["suggestion"], "excerpt": s.get("excerpt"), "source": "llm"})
    review = WritingReview(project_id=d.project.id, section_id=section.id, kind="writing", scores=rep.scores,
                           metrics={**rep.metrics, "criteria": rep.criteria}, issues=issues, created_by=d.user_id)
    d.db.add(review)
    await d.db.commit()
    return review

