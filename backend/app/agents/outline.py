"""Research Outline workflow (Agent 1) and default paper structure."""

from __future__ import annotations

from typing import Any, TypedDict

from langchain_core.runnables import RunnableConfig
from langgraph.graph import END, START, StateGraph
from sqlalchemy import select

from app.agents import prompts
from app.agents.runtime import deps_of, project_brief
from app.models import ResearchSection

DEFAULT_SECTIONS: list[tuple[str, str, float]] = [
    ("abstract", "Abstract", 0.035),
    ("keywords", "Keywords", 0.0),
    ("introduction", "Introduction", 0.11),
    ("background", "Background", 0.07),
    ("related_work", "Related Work", 0.09),
    ("literature_review", "Literature Review", 0.10),
    ("problem_statement", "Problem Statement", 0.04),
    ("objectives", "Research Objectives", 0.03),
    ("methodology", "Proposed Methodology", 0.12),
    ("architecture", "Proposed Architecture / Framework", 0.10),
    ("experiments", "Experiments and Results", 0.12),
    ("discussion", "Discussion", 0.07),
    ("limitations", "Limitations", 0.03),
    ("conclusion", "Conclusion", 0.04),
    ("future_work", "Future Work", 0.025),
    ("references", "References", 0.0),
]
NON_PROSE = {"keywords", "references"}
TECHNICAL_KEYS = {"methodology", "architecture", "experiments", "background"}
EVIDENCE_HEAVY_KEYS = {"related_work", "literature_review", "background", "introduction", "discussion"}


def default_sections(target_words: int) -> list[dict]:
    return [{"key": k, "title": t, "position": i, "word_target": int(target_words * w) or None}
            for i, (k, t, w) in enumerate(DEFAULT_SECTIONS)]


class OutlineState(TypedDict, total=False):
    plan: dict[str, Any]
    outline: list[dict[str, Any]]


async def plan_research(state: OutlineState, config: RunnableConfig) -> OutlineState:
    d = deps_of(config)
    await d.progress("plan", "Research Planner is defining problem, objectives and questions")
    m = d.project.literature_matrix or {}
    gaps = d.project.research_gaps or []
    lit = ""
    if m.get("themes"):
        lit += "Literature themes: " + "; ".join(f"{t.get('name')}: {t.get('summary')}" for t in m["themes"][:8])
    if gaps:
        lit += "\nGap hypotheses: " + "; ".join(g.get("hypothesis", "") for g in gaps[:6])
    data = await d.ask_json(
        "research_planner", "plan_research", prompts.RESEARCH_PLANNER,
        f"{project_brief(d.project)}\n{lit or 'No literature analysed yet.'}\n\n"
        "Draft a research plan for the author to review. Keep any author-provided objectives. Return JSON: "
        '{"problem_statement": "...", "objectives": ["..."], "research_questions": ["..."], '
        '"keywords": ["4-6 keywords"], "contribution_hypotheses": ["claimed contributions phrased as '
        'hypotheses the author must substantiate"]}',
        tier="heavy", max_tokens=1500,
    )
    return {"plan": data if isinstance(data, dict) else {}}


async def build_outline(state: OutlineState, config: RunnableConfig) -> OutlineState:
    d = deps_of(config)
    await d.progress("outline", "Drafting section-by-section outline")
    plan = state.get("plan", {})
    keys = "\n".join(f"- {k}: {t}" for k, t, _ in DEFAULT_SECTIONS if k not in NON_PROSE)
    data = await d.ask_json(
        "research_planner", "build_outline", prompts.RESEARCH_PLANNER,
        f"{project_brief(d.project)}\nPlan: {plan}\n\nSections:\n{keys}\n\n"
        "For each section give 3-6 bullet points describing what it must cover for this paper, including what "
        "evidence or author input it needs (e.g. experimental results the author must supply). Return JSON: "
        '{"sections": [{"key": "introduction", "points": ["..."], "author_input_needed": ["..."]}]}',
        tier="standard", max_tokens=2500,
    )
    return {"outline": data.get("sections", []) if isinstance(data, dict) else []}


async def persist(state: OutlineState, config: RunnableConfig) -> OutlineState:
    d = deps_of(config)
    p = d.project
    plan = state.get("plan", {})
    if not p.problem_statement and plan.get("problem_statement"):
        p.problem_statement = plan["problem_statement"]
    if not p.objectives and plan.get("objectives"):
        p.objectives = [o for o in plan["objectives"] if isinstance(o, str)]
    if not p.research_questions and plan.get("research_questions"):
        p.research_questions = [q for q in plan["research_questions"] if isinstance(q, str)]
    if not p.keywords and plan.get("keywords"):
        p.keywords = [k for k in plan["keywords"] if isinstance(k, str)][:8]
    sections = {s.key: s for s in (await d.db.scalars(
        select(ResearchSection).where(ResearchSection.project_id == p.id))).all()}
    if not sections:
        for spec in default_sections(p.target_word_count):
            s = ResearchSection(project_id=p.id, **spec)
            d.db.add(s)
            sections[s.key] = s
    for item in state.get("outline", []):
        if not isinstance(item, dict) or item.get("key") not in sections:
            continue
        pts = [x for x in item.get("points", []) if isinstance(x, str)]
        need = [x for x in item.get("author_input_needed", []) if isinstance(x, str)]
        guidance = "\n".join(f"- {x}" for x in pts)
        if need:
            guidance += "\nAuthor input needed:\n" + "\n".join(f"- {x}" for x in need)
        sec = sections[item["key"]]
        if not sec.guidance:
            sec.guidance = guidance
    if plan.get("contribution_hypotheses"):
        p.literature_matrix = {**(p.literature_matrix or {}),
                               "contribution_hypotheses": plan["contribution_hypotheses"]}
    await d.db.commit()
    return {}


def build_outline_graph():
    g = StateGraph(OutlineState)
    g.add_node("plan_research", plan_research)
    g.add_node("build_outline", build_outline)
    g.add_node("persist", persist)
    g.add_edge(START, "plan_research")
    g.add_edge("plan_research", "build_outline")
    g.add_edge("build_outline", "persist")
    g.add_edge("persist", END)
    return g.compile()


outline_graph = build_outline_graph()
