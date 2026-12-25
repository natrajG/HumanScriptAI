"""Build a read-only thesis diff; apply only selected changes from the stored run."""

import uuid
from collections.abc import Sequence

from app.models import ResearchProject, ResearchSection
from app.schemas.api import OutlineApproval
from app.services.section_tree import BACK_MATTER, FRONT_MATTER, outline_entries

# Key, heading, next body chapter, guidance, evidence needed, author input.
OPTIONS = [
    ("thesis_submission", "Submission details", None, "State the degree and submission purpose.",
     "Official submission wording", "Confirm title, institution, date and award"),
    ("thesis_rights", "Rights and permissions", None, "Document reuse and ownership without assuming consent.",
     "Licences and permissions", "Confirm rights holders and exceptions"),
    ("thesis_acknowledgements", "Acknowledgements", None, "Credit support and funding.",
     "Award records if applicable", "Confirm names, consent and grant details"),
    ("thesis_biography", "Author biography", None, "Include only relevant biographical details.",
     "Verified academic record", "Choose details to disclose"),
    ("thesis_figures", "List of figures", None, "Include only if figures exist.",
     "Final figure captions", "Check numbering and page locations"),
    ("thesis_tables", "List of tables", None, "Include only if tables exist.",
     "Final table captions", "Check numbering and page locations"),
    ("thesis_supplements", "List of supplements", None, "Include only if supplements exist.",
     "Actual supplementary files", "Confirm file names and accessibility"),
    ("research_gaps", "Research gaps", "methodology", "Link each gap to a research question.",
     "Relevant literature and counterexamples", "Validate the scope of each gap"),
    ("publication_overview", "Overview of included papers", "findings", "Explain the relationship between papers.",
     "Publication records and reuse terms", "Clarify individual contributions and publication status"),
    ("publication_synthesis", "Cross-paper synthesis", "discussion", "Connect results across included papers.",
     "Findings and disagreements across papers", "Explain the combined contribution"),
    ("limitations", "Limitations", "conclusion", "Describe limits on interpretation and transferability.",
     "Methodological constraints and contrary evidence", "Identify unresolved uncertainties"),
    ("thesis_appendices", "Appendices", None, "Organize supporting material referenced in the text.",
     "Original supplementary materials", "Check permissions and remove identifying details"),
]


def snapshot(project: ResearchProject, sections: Sequence[ResearchSection]) -> dict:
    return {"project": project.updated_at.isoformat(),
            "sections": {str(s.id): s.updated_at.isoformat() for s in sections}}


def _strings(values) -> list[str]:
    if not isinstance(values, list):
        return []
    return [v.strip() for v in values if isinstance(v, str) and v.strip() and "\x00" not in v][:10]


def _guidance(item: dict, title: str) -> str:
    points = _strings(item.get("points")) or [f"Explain how {title} contributes to the research questions."]
    evidence = _strings(item.get("evidence_needed")) or ["Identify supporting sources or primary materials."]
    inputs = _strings(item.get("author_input_needed")) or ["Confirm scope, interpretation and missing details."]
    return ("\n".join(f"- {p}" for p in points) + "\nEvidence needed: " + "; ".join(evidence)
            + "\nAuthor input needed: " + "; ".join(inputs))


def make_proposal(project: ResearchProject, sections: Sequence[ResearchSection], defaults: list[dict],
                  plan: dict, response: dict, linked_questions: list[str] | None = None) -> dict:
    items = response.get("sections")
    if not isinstance(items, list):
        raise ValueError("Planner did not return a section outline. Run the planner again.")
    by_key = {i["key"]: i for i in items if isinstance(i, dict) and isinstance(i.get("key"), str)}
    known = {s.key for s in sections}
    if not by_key.keys() & (known or {s["key"] for s in defaults}):
        raise ValueError("Planner did not recognize any requested sections. Run the planner again.")
    fields = {}
    problem = plan.get("problem_statement")
    if not project.problem_statement and isinstance(problem, str) and problem.strip() and "\x00" not in problem:
        fields["problem_statement"] = problem.strip()
    for field in ("objectives", "research_questions", "keywords"):
        values = _strings(plan.get(field))
        if not getattr(project, field) and values:
            fields[field] = values[:8] if field == "keywords" else values
    existing = []
    for entry in outline_entries(sections, True):
        s = entry.section
        guidance = None
        if s.status != "approved" and s.key not in ("references", "keywords"):
            if not s.guidance:
                guidance = _guidance(by_key.get(s.key, {}), s.title)
            elif entry.number:
                guidance = "\n".join(f"Research question: {q}" for q in linked_questions or []
                                     if q not in s.guidance) or None
        existing.append({"key": s.key, "title": entry.title, "guidance": guidance,
                         "append": bool(s.guidance and guidance), "generated": s.key in by_key})
    additions = []
    titles = {s.title.strip().casefold() for s in sections}

    def add(key, title, before, item, generated=False):
        if key in known or title.casefold() in titles:
            return
        titles.add(title.casefold())
        known.add(key)
        anchor = next((s for s in sections if s.key == before and s.parent_id is None
                       and s.key not in FRONT_MATTER + BACK_MATTER), None)
        placement = ("Front matter" if key in FRONT_MATTER else "Back matter" if key in BACK_MATTER else
                     f"Before {anchor.title}" if anchor else "End of body")
        additions.append({"key": key, "title": title, "before": anchor.key if anchor else None,
                          "placement": placement, "guidance": _guidance(item, title), "generated": generated})

    if not sections:
        for spec in defaults:
            key = spec["key"]
            add(key, spec["title"], None, by_key.get(key, {}), key in by_key)
    for key, title, before, points, evidence, author in OPTIONS:
        add(key, title, before, {"points": [points], "evidence_needed": [evidence], "author_input_needed": [author]})
    extra = response.get("additional_chapters")
    if isinstance(extra, list):
        for item in extra[:6]:
            if not isinstance(item, dict):
                continue
            title = item.get("title")
            if isinstance(title, str) and title.strip() and len(title) <= 300 and "\x00" not in title:
                add(f"chapter_{uuid.uuid4().hex}", title.strip(), item.get("before"), item, True)
    return {"base": snapshot(project, sections), "plan": fields, "existing": existing, "additions": additions}


def apply_proposal(project: ResearchProject, sections: list[ResearchSection], proposal: dict,
                   selection: OutlineApproval) -> None:
    guidance = {e["key"]: e for e in proposal["existing"] if e["guidance"]}
    choices = {e["key"]: e for e in proposal["additions"]}
    if (set(selection.plan_fields) - proposal["plan"].keys() or set(selection.guidance_keys) - guidance.keys()
            or selection.additions.keys() - choices.keys()):
        raise ValueError("Select only changes offered in this proposal")
    for field in selection.plan_fields:
        setattr(project, field, proposal["plan"][field])
    for section in sections:
        if section.key in selection.guidance_keys:
            entry = guidance[section.key]
            prefix = f"{section.guidance}\n" if entry.get("append") else ""
            section.guidance = prefix + entry["guidance"]
    titles = {s.title.strip().casefold() for s in sections}
    for key, item in choices.items():
        if key not in selection.additions:
            continue
        title = selection.additions[key].strip()
        if title.casefold() in titles:
            raise ValueError(f"Choose a distinct title for {title}")
        titles.add(title.casefold())
        index = next((i for i, s in enumerate(sections) if s.key == item["before"]), len(sections))
        sections.insert(index, ResearchSection(id=uuid.uuid4(), project_id=project.id, key=key, title=title,
                                               guidance=item["guidance"]))
