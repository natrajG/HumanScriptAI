"""Research Discovery workflow (Agents 1 + 2): query planning, federated search, ranking,
per-paper analysis, literature matrix and research-gap hypotheses."""

from __future__ import annotations

import math
from typing import Any, TypedDict

from langchain_core.runnables import RunnableConfig
from langgraph.graph import END, START, StateGraph
from sqlalchemy import select

from app.agents import prompts
from app.agents.runtime import deps_of, project_brief
from app.core.logging import get_logger
from app.models import ResearchSource
from app.services.academic.search import default_providers_for, federated_search, normalize_title
from app.services.embeddings import EmbeddingError, embed_texts

log = get_logger(__name__)


class DiscoveryState(TypedDict, total=False):
    queries: list[str]
    providers: list[str]
    per_provider: int
    max_analyze: int
    records: list[dict]
    search_errors: dict[str, str]
    new_source_ids: list[str]
    analyzed: int
    matrix: dict[str, Any]
    gaps: list[dict[str, Any]]


async def plan_queries(state: DiscoveryState, config: RunnableConfig) -> DiscoveryState:
    d = deps_of(config)
    await d.progress("plan_queries", "Research Planner is formulating search queries")
    if state.get("queries"):
        return {}
    data = await d.ask_json(
        "research_planner", "plan_queries", prompts.RESEARCH_PLANNER,
        f"{project_brief(d.project)}\n\nPropose 4 concise scholarly search queries (3-8 words each) that "
        "together cover the core problem, competing approaches, and evaluation of this topic. "
        'Return JSON: {"queries": ["..."]}', tier="light", max_tokens=300,
    )
    queries = [q for q in (data.get("queries") if isinstance(data, dict) else []) or [] if isinstance(q, str)]
    base = d.project.topic if len(d.project.topic) < 120 else d.project.title
    return {"queries": list(dict.fromkeys([base, *queries]))[:5]}


async def search(state: DiscoveryState, config: RunnableConfig) -> DiscoveryState:
    d = deps_of(config)
    providers = state.get("providers") or default_providers_for(d.project.domain)
    await d.progress("search", f"Searching {', '.join(providers)}")
    merged: dict[str, dict] = {}
    errors: dict[str, str] = {}
    for q in state["queries"]:
        res = await federated_search(q, providers, state.get("per_provider", 6))
        errors.update(res["errors"])
        for r in res["records"]:
            key = r.doi or normalize_title(r.title)
            merged.setdefault(key, r.to_dict())
    return {"records": list(merged.values()), "search_errors": errors}


async def store(state: DiscoveryState, config: RunnableConfig) -> DiscoveryState:
    d = deps_of(config)
    existing = (await d.db.execute(
        select(ResearchSource.doi, ResearchSource.title).where(ResearchSource.project_id == d.project.id)
    )).all()
    dois = {x.doi for x in existing if x.doi}
    titles = {normalize_title(x.title) for x in existing}
    new_ids = []
    for r in state.get("records", []):
        if (r["doi"] and r["doi"] in dois) or normalize_title(r["title"]) in titles:
            continue
        src = ResearchSource(
            project_id=d.project.id, provider=r["provider"], external_id=r.get("external_id"), doi=r.get("doi"),
            title=r["title"], authors=r.get("authors") or [], year=r.get("year"), venue=r.get("venue"),
            abstract=r.get("abstract"), url=r.get("url"), pdf_url=r.get("pdf_url"),
            citation_count=r.get("citation_count"), included=False,
            extra={k: r.get(k) for k in ("volume", "issue", "pages", "publisher", "entry_type") if r.get(k)},
        )
        d.db.add(src)
        await d.db.flush()
        new_ids.append(str(src.id))
        if src.doi:
            dois.add(src.doi)
        titles.add(normalize_title(src.title))
    await d.db.commit()
    await d.progress("store", f"Stored {len(new_ids)} new sources")
    return {"new_source_ids": new_ids}


def _cos(a: list[float], b: list[float]) -> float:
    dot = sum(x * y for x, y in zip(a, b, strict=False))
    na, nb = math.sqrt(sum(x * x for x in a)), math.sqrt(sum(y * y for y in b))
    return dot / (na * nb) if na and nb else 0.0


async def embed_and_rank(state: DiscoveryState, config: RunnableConfig) -> DiscoveryState:
    d = deps_of(config)
    await d.progress("rank", "Embedding and ranking sources by semantic relevance")
    sources = (await d.db.scalars(select(ResearchSource).where(ResearchSource.project_id == d.project.id))).all()
    todo = [s for s in sources if s.embedding is None]
    try:
        [topic_vec] = await embed_texts([f"{d.project.title}. {d.project.topic}"])
        if todo:
            vecs = await embed_texts([f"{s.title}. {s.abstract or ''}" for s in todo])
            for s, v in zip(todo, vecs, strict=True):
                s.embedding = v
        for s in sources:
            if s.embedding is not None:
                s.relevance_score = round(_cos(topic_vec, list(s.embedding)), 4)
    except EmbeddingError as e:
        log.warning("ranking_without_embeddings", error=str(e))
        for s in sources:
            s.relevance_score = s.relevance_score or 0.0
    # Auto-include the most relevant new sources that have abstracts; author can change inclusion.
    new = {str(x) for x in state.get("new_source_ids", [])}
    ranked = sorted([s for s in sources if str(s.id) in new], key=lambda s: -(s.relevance_score or 0))
    for i, s in enumerate(ranked):
        s.included = i < state.get("max_analyze", 15) and bool(s.abstract)
    await d.db.commit()
    return {}


async def analyze_sources(state: DiscoveryState, config: RunnableConfig) -> DiscoveryState:
    d = deps_of(config)
    sources = (await d.db.scalars(
        select(ResearchSource).where(ResearchSource.project_id == d.project.id, ResearchSource.included.is_(True),
                                     ResearchSource.abstract.is_not(None))
        .order_by(ResearchSource.relevance_score.desc().nulls_last())
    )).all()
    pending = [s for s in sources if not (s.analysis or {}).get("findings")][: state.get("max_analyze", 15)]
    await d.progress("analyze", f"Literature Specialist analysing {len(pending)} papers")
    count = 0
    for i in range(0, len(pending), 3):
        batch = pending[i : i + 3]
        listing = "\n\n".join(f"[{j}] {s.title} ({s.year or 'n.d.'})\nAbstract: {s.abstract[:1800]}"
                              for j, s in enumerate(batch))
        try:
            data = await d.ask_json(
                "literature_specialist", "analyze_sources", prompts.LITERATURE_SPECIALIST,
                f"Research context: {d.project.title} — {d.project.topic}\n\nPapers:\n{listing}\n\n"
                "For each paper, extract strictly from its abstract. Use \"not reported\" when absent. Return JSON: "
                '{"papers": [{"index": 0, "themes": ["2-4 short theme labels"], "problem": "...", '
                '"methodology": "...", "dataset": "...", "findings": "...", "limitations": "...", '
                '"relevance": "one sentence on relevance to the research context"}]}',
                tier="standard", max_tokens=1600, contribution="extracted",
            )
        except Exception as e:  # noqa: BLE001 - continue with remaining batches
            log.warning("analyze_batch_failed", error=str(e)[:200])
            continue
        for item in (data.get("papers", []) if isinstance(data, dict) else []):
            idx = item.get("index")
            if not isinstance(idx, int) or not 0 <= idx < len(batch):
                continue
            s = batch[idx]
            s.themes = [t for t in item.get("themes", []) if isinstance(t, str)][:4]
            s.analysis = {k: item.get(k) for k in ("problem", "methodology", "dataset", "findings", "limitations",
                                                    "relevance")}
            s.analysis["basis"] = "abstract"  # analysis is derived from abstract/metadata only
            count += 1
        await d.db.commit()
    return {"analyzed": count}


async def synthesize(state: DiscoveryState, config: RunnableConfig) -> DiscoveryState:
    d = deps_of(config)
    await d.progress("synthesize", "Building literature matrix and research-gap hypotheses")
    sources = (await d.db.scalars(
        select(ResearchSource).where(ResearchSource.project_id == d.project.id, ResearchSource.included.is_(True))
        .order_by(ResearchSource.relevance_score.desc().nulls_last()).limit(20)
    )).all()
    analysed = [s for s in sources if (s.analysis or {}).get("findings")]
    if not analysed:
        return {"matrix": {}, "gaps": []}
    label = {f"S{i + 1}": s for i, s in enumerate(analysed)}
    listing = "\n".join(
        f"[{k}] {s.title} ({s.year}) | themes: {', '.join(s.themes)} | method: {s.analysis.get('methodology')} | "
        f"findings: {s.analysis.get('findings')} | limitations: {s.analysis.get('limitations')}"
        for k, s in label.items()
    )
    data = await d.ask_json(
        "literature_specialist", "synthesize_literature", prompts.LITERATURE_SPECIALIST,
        f"{project_brief(d.project)}\n\nAnalysed literature:\n{listing}\n\n"
        "Synthesise ONLY from the analyses above. Return JSON:\n"
        '{"themes": [{"name": "...", "summary": "...", "sources": ["S1"]}],\n'
        ' "common_approaches": [{"approach": "...", "sources": ["S2"]}],\n'
        ' "limitations": [{"limitation": "...", "sources": ["S3"]}],\n'
        ' "gaps": [{"hypothesis": "possible gap stated as a hypothesis", "rationale": "...", '
        '"potential_contribution": "...", "supporting_sources": ["S1"], "confidence": "low|medium|high"}]}',
        tier="heavy", max_tokens=2500,
    )
    if not isinstance(data, dict):
        data = {}

    def resolve(items: list, key: str = "sources") -> list:
        out = []
        for it in items or []:
            if not isinstance(it, dict):
                continue
            ids = [str(label[x].id) for x in it.get(key, []) if isinstance(x, str) and x in label]
            out.append({**it, key: ids})
        return out

    matrix = {
        "themes": resolve(data.get("themes", [])),
        "common_approaches": resolve(data.get("common_approaches", [])),
        "limitations": resolve(data.get("limitations", [])),
        "rows": [{"source_id": str(s.id), "title": s.title, "year": s.year, "themes": s.themes, **s.analysis}
                 for s in analysed],
    }
    gaps = [{**g, "status": "hypothesis", "author_validated": False}
            for g in resolve(data.get("gaps", []), "supporting_sources")]
    d.project.literature_matrix = matrix
    d.project.research_gaps = gaps
    await d.db.commit()
    return {"matrix": matrix, "gaps": gaps}


def build_discovery_graph():
    g = StateGraph(DiscoveryState)
    g.add_node("plan_queries", plan_queries)
    g.add_node("search", search)
    g.add_node("store", store)
    g.add_node("embed_and_rank", embed_and_rank)
    g.add_node("analyze_sources", analyze_sources)
    g.add_node("synthesize", synthesize)
    g.add_edge(START, "plan_queries")
    g.add_edge("plan_queries", "search")
    g.add_edge("search", "store")
    g.add_edge("store", "embed_and_rank")
    g.add_edge("embed_and_rank", "analyze_sources")
    g.add_edge("analyze_sources", "synthesize")
    g.add_edge("synthesize", END)
    return g.compile()


discovery_graph = build_discovery_graph()
